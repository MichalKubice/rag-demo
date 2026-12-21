import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from answer_fixtures import StructuredLLM
from fastapi import HTTPException
from test_generations import backend as backend

from app.config import settings
from app.models.answers import QueryRewrite, StructuredAnswer
from app.models.requests import HistoryMessage, QueryRequest, QuerySettings
from app.services.generation import build_prompt, model_encoding, structured_model, validate_history
from app.services.rag_service import QueryCache, RagService
from app.services.retrieval import prompt_tokens
from evals.harness import MeteredProviders
from evals.models import EvaluationError


async def ready(backend, llm=None):
    ingestion, index, embeddings, tenant, store = backend
    await ingestion.index("demo")
    llm = llm or StructuredLLM()
    service = RagService(index, embeddings, llm, str(tenant.parents[1]), 120, 10, store=store)
    request = QueryRequest(tenant_id="demo", query="doprava", session_id="fixture")
    return service, request, llm


@pytest.mark.asyncio
async def test_used_evidence_only_is_canonical_and_document_instructions_are_data(backend):
    service, request, llm = await ready(backend)
    chunk = service.store.require_active("demo").prepared.chunks[0]
    llm.ids = [chunk.chunk_id]
    result = await service.process_query(request)
    citation = result.citations[0]
    assert result.response_source == "rag" and not result.insufficient_evidence
    assert citation.snippet == chunk.original_text[:300]
    assert (citation.source_id, citation.source_version, citation.title) == (chunk.source_id, chunk.source_version, chunk.title)
    messages = llm.calls[0][1].to_messages()
    assert chunk.original_text not in messages[0].content
    payload = json.loads(messages[1].content)
    assert payload["question"] == request.query and payload["evidence"][0]["text"] == chunk.original_text
    assert llm.calls[0][2]["max_tokens"] == settings.answer_output_tokens


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["foreign", "unselected", "duplicate", "empty",
                                     "insufficient", "parse", "blank", "oversized"])
async def test_invalid_evidence_and_structured_output_explicitly_refuse(backend, failure):
    service, request, llm = await ready(backend)
    chunk = service.store.require_active("demo").prepared.chunks[0]
    if failure in {"foreign", "unselected"}:
        llm.ids = ["atelier-foreign" if failure == "foreign" else "demo-unselected"]
    elif failure == "duplicate":
        llm.ids = [chunk.chunk_id, chunk.chunk_id]
    elif failure == "empty":
        llm.ids = []
    elif failure == "insufficient":
        llm.insufficient = True
    elif failure == "parse":
        llm.parsing_error = ValueError("fixture")
    elif failure == "blank":
        llm.text = " "
    else:
        llm.text = "word " * 1000
    response = await service.process_query(request)
    assert response.response_source == "fallback" and response.insufficient_evidence
    assert response.citations == [] and response.generation_id
    assert "dostatek informací" in response.text


@pytest.mark.asyncio
async def test_empty_context_never_calls_answer_and_provider_error_is_not_refusal(backend):
    service, request, llm = await ready(backend)
    service._index.query = AsyncMock(return_value={"matches": []})
    assert (await service.process_query(request)).response_source == "fallback"
    assert llm.calls == []
    service._cache.invalidate("demo")
    chunk_id = service.store.require_active("demo").prepared.chunks[0].chunk_id
    service._index.query = AsyncMock(return_value={"matches": [{"id": chunk_id}]})
    llm.error = RuntimeError("provider fixture")
    with pytest.raises(RuntimeError, match="provider fixture"):
        await service.process_query(request)


@pytest.mark.asyncio
async def test_history_limit_before_providers_and_literal_special_tokens_are_text(backend):
    service, request, llm = await ready(backend)
    assert validate_history([HistoryMessage(role="user", content="<|endoftext|><|im_start|>")], "gpt-4o-mini") > 0
    service._embeddings.aembed_query.reset_mock()
    history = [HistoryMessage(role="user", content="word " * 1900), HistoryMessage(role="assistant", content="word " * 1900)]
    with pytest.raises(HTTPException) as failure:
        await service.process_query(request.model_copy(update={"history": history}))
    assert failure.value.status_code == 400
    service._embeddings.aembed_query.assert_not_awaited()
    assert llm.calls == []


@pytest.mark.asyncio
async def test_histories_settings_and_generation_switch_isolate_cache(backend):
    service, request, llm = await ready(backend)
    first = await service.process_query(request)
    llm.text = "jiná historie"
    history_request = request.model_copy(update={"history": [HistoryMessage(role="user", content="předchozí otázka")]})
    second = await service.process_query(history_request)
    assert second.text != first.text and len(llm.calls) == 2
    assert (await service.process_query(request)).text == first.text
    llm.text = "jiné nastavení"
    await service.process_query(request.model_copy(update={"settings": QuerySettings(top_k=1)}))
    assert len(llm.calls) == 3
    ingestion, _index, _embeddings, tenant, _store = backend
    (tenant / "source.txt").write_text("Nová původní informace o dopravě.")
    await ingestion.index("demo")
    response = await service.process_query(request)
    assert response.generation_id != first.generation_id and len(llm.calls) == 4
    (tenant.parents[1] / "demo.json").write_text('{"id":"demo","enabled":false}')
    with pytest.raises(HTTPException):
        await service.process_query(request)


def test_cache_ttl_lru_tenant_isolation_and_deep_copies(monkeypatch):
    from app.services.generation import make_fallback_response
    now = [1.0]
    monkeypatch.setattr("app.services.rag_service.time.monotonic", lambda: now[0])
    cache = QueryCache(ttl_s=10, max_entries=2)
    response = make_fallback_response("generic")
    cache.set("demo", "g", "q", response)
    cache.set("atelier", "g", "q", response.model_copy(update={"text": "atelier"}))
    found = cache.get("demo", "g", "q")
    found.text = "mutated"
    assert cache.get("demo", "g", "q").text == response.text
    assert cache.get("atelier", "g", "q").text == "atelier"
    cache.set("demo", "g", "other", response)
    assert cache.get("demo", "g", "q") is None
    now[0] = 12.0
    assert cache.get("atelier", "g", "q") is None
    assert len(cache._store) <= 2


@pytest.mark.asyncio
async def test_optional_rewrite_uses_history_only_for_retrieval_and_accumulates_raw_usage(backend, monkeypatch):
    monkeypatch.setattr(settings, "rewrite_enabled", True)
    service, request, llm = await ready(backend)
    meter = MeteredProviders(service._embeddings, llm, 4)
    service._embeddings, service._llm = meter, meter
    request = request.model_copy(update={"history": [HistoryMessage(role="user", content="Jak je to s dopravou?")]})
    response = await service.process_query(request)
    assert response.response_source == "rag"
    assert [call[0] for call in llm.calls] == [QueryRewrite, StructuredAnswer]
    assert json.loads(llm.calls[1][1].to_messages()[-1].content)["question"] == request.query
    meter.embeddings.aembed_query.assert_awaited_with(llm.query)
    assert meter.tokens == {"input_tokens": 20, "output_tokens": 8, "total_tokens": 28}
    assert meter.calls == 3
    meter.spend()
    with pytest.raises(EvaluationError):
        meter.spend()


@pytest.mark.asyncio
async def test_rewrite_cancellation_leaves_no_answer_or_cache(backend, monkeypatch):
    monkeypatch.setattr(settings, "rewrite_enabled", True)
    service, request, llm = await ready(backend)
    started = asyncio.Event()
    stopped = asyncio.Event()

    class BlockingLLM:
        def with_structured_output(self, schema, **kwargs):
            from langchain_core.runnables import RunnableLambda
            async def block(_prompt):
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    stopped.set()
            return RunnableLambda(block)

    service._llm = BlockingLLM()
    service._embeddings.aembed_query.reset_mock()
    request = request.model_copy(update={"history": [HistoryMessage(role="user", content="předchozí")]})
    task = asyncio.create_task(service.process_query(request))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert stopped.is_set() and not service._cache._store
    service._embeddings.aembed_query.assert_not_awaited()


def test_full_input_counts_schema_history_and_rewrite_and_installed_strict_model():
    from langchain_openai import ChatOpenAI
    encoding = model_encoding("gpt-4o-mini")
    prompt = build_prompt()
    base = prompt_tokens(prompt, "q", [], encoding)
    history = [HistoryMessage(role="assistant", content="předchozí odpověď")]
    assert prompt_tokens(prompt, "q", [], encoding, history=history, rewrite_tokens=128) > base + 128
    assert structured_model(ChatOpenAI(api_key="offline-fixture", model="gpt-4o-mini"), StructuredAnswer,
                            output_tokens=512) is not None


@pytest.mark.asyncio
async def test_existing_but_unselected_id_refuses_and_two_tenants_never_share_context(backend, monkeypatch):
    from unittest.mock import Mock

    from test_retrieval import snapshot
    service, request, llm = await ready(backend)
    demo = snapshot(["demo original one", "demo original two"])
    atelier = snapshot(["atelier original"], tenant="atelier")
    snapshots = {"demo": demo, "atelier": atelier}
    service.store = Mock(require_active=lambda tenant, **_kwargs: snapshots[tenant])
    monkeypatch.setattr(service._index, "query", AsyncMock(side_effect=lambda **kwargs: {
        "matches": [{"id": chunk.chunk_id} for snap in snapshots.values()
                    if snap.manifest.namespace == kwargs["namespace"] for chunk in snap.prepared.chunks]}))
    (backend[3].parents[1] / "atelier.json").write_text('{"id":"atelier","enabled":true}')
    llm.ids = ["demo-1"]
    limited = request.model_copy(update={"settings": QuerySettings(top_k=1)})
    assert (await service.process_query(limited)).response_source == "fallback"
    service._cache.invalidate("demo")
    llm.ids = None
    first = await service.process_query(request)
    second = await service.process_query(request.model_copy(update={"tenant_id": "atelier"}))
    assert first.generation_id == second.generation_id  # Tenant is an independent cache boundary.
    assert all(c.source_id == "source-demo" for c in first.citations)
    assert all(c.source_id == "source-atelier" for c in second.citations)
    assert len(llm.calls) == 3


@pytest.mark.asyncio
async def test_parse_failure_still_meters_actual_usage_and_missing_usage_stays_null():
    from unittest.mock import Mock

    from langchain_core.runnables import RunnableLambda
    meter = MeteredProviders(Mock(), StructuredLLM(parsing_error=ValueError("parse")), 2)
    envelope = await structured_model(meter, StructuredAnswer, output_tokens=512).ainvoke(
        build_prompt().invoke({"input_data": '{"evidence":[]}'}))
    assert envelope["parsing_error"] is not None and meter.tokens["total_tokens"] == 14
    meter.llm = Mock(with_structured_output=lambda *_args, **_kwargs: RunnableLambda(
        lambda _prompt: {"raw": None, "parsed": None, "parsing_error": ValueError("missing")}))
    await structured_model(meter, StructuredAnswer, output_tokens=512).ainvoke(build_prompt().invoke({"input_data": '{}'}))
    assert meter.tokens is None and meter.usage_calls[0]["total_tokens"] == 14
