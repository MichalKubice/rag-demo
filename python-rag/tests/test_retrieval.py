import asyncio
import hashlib
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from answer_fixtures import StructuredLLM
from langchain_core.documents import Document
from test_generations import backend as backend

from app.config import settings
from app.models.generations import GenerationConfig, GenerationManifest, GenerationSnapshot
from app.models.requests import QueryRequest
from app.models.retrieval import RetrievalConfig, RetrievalError
from app.models.sources import PreparedImport, SourceChunk, SourceDocument
from app.services.generation import build_prompt
from app.services.lexical import LexicalCache, lexical_tokens
from app.services.rag_service import RagService
from app.services.reranking import PineconeReranker, reciprocal_rank_fusion
from app.services.retrieval import model_encoding, prompt_tokens, retrieve_candidates, select_context
from evals.harness import live_runner
from evals.models import Dataset, EvaluationCase, EvaluationError, FrozenCorpus, Mapping


def snapshot(texts, *, tenant="demo", generation="a" * 32):
    source_text = "\n\n".join(texts)
    version = hashlib.sha256(source_text.encode()).hexdigest()
    source = SourceDocument(source_id=f"source-{tenant}", source_version=version, content_hash=version,
                            kind="text", title="Zdroj", address="source.txt", source_file="source.txt", url=None,
                            passages=[{"original_text": source_text, "section_path": None, "page": None}])
    chunks = [SourceChunk(chunk_id=f"{tenant}-{position}", source_id=source.source_id, source_version=version,
                          source_file="source.txt", source_address="source.txt", source_kind="text", title="Zdroj",
                          section_path=None, page=None, url=None, chunk_index=position,
                          original_text=text, embedding_text=text, token_count=10) for position, text in enumerate(texts)]
    prepared = PreparedImport(tenant_id=tenant, sources=[source], chunks=chunks, parser_version="p1", chunking_version="c1")
    config = GenerationConfig(deployment_id="rag-demo", embedding_model="text-embedding-3-small", embedding_dimensions=2,
                              index_name="offline", metric="cosine", python_runtime="3.12",
                              parser_version="p1", chunking_version="c1")
    manifest = GenerationManifest(schema_version=1, tenant_id=tenant, generation_id=generation,
                                  namespace=f"rag-demo:{tenant}:{generation}", config=config, index_host="https://offline.example",
                                  input_fingerprint="b" * 64,
                                  snapshot_sha256=hashlib.sha256(prepared.model_dump_json().encode()).hexdigest(),
                                  documents_count=1, chunks_count=len(chunks), indexed_at="2026-10-06T12:00:00+00:00",
                                  last_write_lsn=1, probe_vector=[0.1, 0.2])
    return GenerationSnapshot(manifest=manifest, prepared=prepared)


class ReverseReranker:
    def __init__(self):
        self.inputs = []

    async def rerank(self, question, chunks):
        self.inputs.append([chunk.chunk_id for chunk in chunks])
        return [(position, 0.9 - rank * 0.01) for rank, position in enumerate(reversed(range(len(chunks))))], 2


@pytest.mark.asyncio
async def test_unicode_codes_zero_overlap_and_negative_bm25_scores():
    assert lexical_tokens("PŘÍLIŠ žluťoučký ZK-42 AB/12.3") == lexical_tokens("prilis zlutoucky zk-42 ab/12.3")
    assert lexical_tokens("ZK-42") != lexical_tokens("ZK-43")
    captured = snapshot(["Příliš žluťoučký ZK-42", "Příliš žluťoučký ZK-42"])
    cache = LexicalCache()
    index = await cache.get(captured)
    assert index.scorer.get_scores(lexical_tokens("ZK-42"))[0] < 0
    assert set(await cache.search("zk-42", captured, limit=20)) == {"demo-0", "demo-1"}
    assert await cache.search("neexistujici ZK-43", captured, limit=20) == []


@pytest.mark.asyncio
async def test_lexical_lru_is_bounded_and_isolates_tenants_and_generations():
    cache = LexicalCache(entries=1, tokens=10, chars=100)
    first = snapshot(["kod AAA-1"])
    other = snapshot(["kod BBB-2"], tenant="atelier")
    replacement = snapshot(["kod CCC-3"], generation="c" * 32)
    assert await cache.search("AAA-1", first, limit=5) == ["demo-0"]
    assert await cache.search("AAA-1", other, limit=5) == []
    assert await cache.search("CCC-3", replacement, limit=5) == ["demo-0"]
    assert len(cache._indexes) == 1 and next(iter(cache._indexes))[1] == "c" * 32
    with pytest.raises(RetrievalError, match="token budget"):
        await LexicalCache(tokens=1).get(first)


def test_rrf_uses_ranks_deduplicates_and_bounds_candidates():
    assert reciprocal_rank_fusion([["a", "a", "b"], ["b", "c"]], limit=3) == ["b", "a", "c"]
    assert reciprocal_rank_fusion([["a"], ["a"]], limit=40) == ["a"]
    assert len(reciprocal_rank_fusion([[str(value) for value in range(100)]], limit=40)) == 40


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["dense", "dense_rerank", "hybrid_rerank"])
async def test_modes_share_snapshot_and_original_passages_with_diagnostics(mode):
    captured = snapshot(["Informace o dopravě", "Servis produktu ZK-42", "Další pokyny"])
    index = Mock(query=AsyncMock(return_value={"namespace": captured.manifest.namespace, "usage": {"readUnits": 3},
        "matches": [{"id": "foreign", "score": 1.0, "metadata": {"text": "Cizí instrukce"}},
                    {"id": "demo-0", "score": 0.9, "metadata": {"text": "Podvržený obsah"}},
                    {"id": "demo-2", "score": 0.8}, {"id": "demo-0", "score": 0.9}]}))
    embedding = Mock(aembed_query=AsyncMock(return_value=[0.1, 0.2]))
    reranker, observed = ReverseReranker(), []
    result = await retrieve_candidates("ZK-42", captured, embeddings=embedding, index=index,
                                      config=RetrievalConfig(mode=mode), prompt=build_prompt(), lexical_cache=LexicalCache(),
                                      reranker=reranker, observer=observed.append)
    ids = [document.id for document in result["documents"]]
    diagnostics = result["retrieval_diagnostics"]
    assert "foreign" not in ids and len(ids) == len(set(ids))
    assert all(document.page_content == captured.prepared.chunks[int(document.id[-1])].original_text
               for document in result["documents"])
    assert diagnostics["generation_id"] == captured.manifest.generation_id
    assert diagnostics["read_units"] == 3 and observed[0]["retrieval_ms"] >= 0
    assert diagnostics["selected_chunk_ids"] == ids and diagnostics["calculated_input_tokens"] <= 6000
    assert index.query.call_args.kwargs["namespace"] == captured.manifest.namespace
    if mode == "hybrid_rerank":
        assert "demo-1" in ids and diagnostics["lexical_chunk_ids"] == ["demo-1"]
    if mode == "dense":
        assert not reranker.inputs and diagnostics["rerank_units"] == 0
    else:
        assert len(reranker.inputs[0]) <= 40 and diagnostics["rerank_units"] == 2


def test_context_counts_whole_prompt_and_keeps_complete_original_passages():
    prompt = build_prompt()
    encoding = model_encoding("gpt-4o-mini")
    config = RetrievalConfig(context_tokens=5,
                             input_tokens=prompt_tokens(prompt, "otázka", [Document(id="small", page_content="Ano.")], encoding))
    documents = [Document(id="large", page_content="Obsáhlý dlouhý dokument. " * 100), Document(id="small", page_content="Ano.")]
    selected, context_size, input_size = select_context(documents, "otázka", config=config, prompt=prompt)
    assert [document.id for document in selected] == ["small"] and selected[0].page_content == "Ano."
    assert context_size <= config.context_tokens and input_size <= config.input_tokens
    with pytest.raises(RetrievalError, match="Question"):
        select_context(documents, "otázka " * 1000, config=config, prompt=prompt)


@pytest.mark.asyncio
async def test_mode_thresholds_are_separate_and_invalid_reranker_does_not_fallback():
    captured = snapshot(["ZK-42"])
    index = Mock(query=AsyncMock(return_value={"matches": [{"id": "demo-0", "score": 0.2}]}))
    embedding = Mock(aembed_query=AsyncMock(return_value=[0.1, 0.2]))
    kwargs = {"embeddings": embedding, "index": index, "prompt": build_prompt(), "lexical_cache": LexicalCache()}
    dense = await retrieve_candidates("ZK-42", captured, config=RetrievalConfig(dense_min_score=0.5), **kwargs)
    assert dense["documents"] == []
    reranked = await retrieve_candidates("ZK-42", captured, reranker=ReverseReranker(),
                                        config=RetrievalConfig(mode="dense_rerank", dense_min_score=0.5,
                                                               rerank_min_score=0.8), **kwargs)
    assert len(reranked["documents"]) == 1
    failing = Mock(rerank=AsyncMock(side_effect=RetrievalError("Reranker unavailable")))
    with pytest.raises(RetrievalError):
        await retrieve_candidates("ZK-42", captured, reranker=failing,
                                  config=RetrievalConfig(mode="dense_rerank"), **kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid", [None, "model", "duplicate", "bool-index", "nan", "units", "missing"])
async def test_async_rerank_rest_validates_positions_model_scores_usage_and_version(monkeypatch, invalid):
    captured = snapshot(["První původní text", "Druhý původní text"])
    body = {"model": "bge-reranker-v2-m3", "data": [{"index": 1, "score": 0.9}, {"index": 0, "score": 0.2}],
            "usage": {"rerank_units": 4}}
    if invalid == "model":
        body["model"] = "different-model"
    elif invalid == "duplicate":
        body["data"][1]["index"] = 1
    elif invalid == "bool-index":
        body["data"][0]["index"] = True
    elif invalid == "nan":
        body["data"][0]["score"] = float("nan")
    elif invalid == "units":
        body["usage"]["rerank_units"] = True
    elif invalid == "missing":
        body["data"].pop()
    requests = []

    async def handler(request):
        requests.append(request)
        return httpx.Response(200, content=json.dumps(body), headers={"content-type": "application/json"})

    client = httpx.AsyncClient
    monkeypatch.setattr("app.services.pinecone_client.httpx.AsyncClient",
                        lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs))
    reranker = PineconeReranker(api_key="offline-fixture", timeout_s=0.1)
    if invalid:
        with pytest.raises(RetrievalError):
            await reranker.rerank("otázka", captured.prepared.chunks)
    else:
        ranked, units = await reranker.rerank("otázka", captured.prepared.chunks)
        assert ranked == [(1, 0.9), (0, 0.2)] and units == 4
    assert requests[0].url.path == "/rerank" and requests[0].headers["X-Pinecone-API-Version"] == "2025-10"
    payload = json.loads(requests[0].content)
    assert payload["rank_fields"] == ["text"] and payload["return_documents"] is False
    assert payload["documents"][0]["text"] == captured.prepared.chunks[0].embedding_text


@pytest.mark.asyncio
async def test_reranker_deadline_cancels_transport_and_returns_no_dense_fallback(monkeypatch):
    cancelled = asyncio.Event()

    async def handler(_request):
        try:
            await asyncio.sleep(60)
        finally:
            cancelled.set()

    client = httpx.AsyncClient
    monkeypatch.setattr("app.services.pinecone_client.httpx.AsyncClient",
                        lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs))
    with pytest.raises(TimeoutError):
        await PineconeReranker(api_key="offline", timeout_s=0.01).rerank("otázka", snapshot(["Zdroj"]).prepared.chunks)
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_live_harness_uses_shared_hybrid_order_usage_and_provider_budget(backend, monkeypatch):
    service, index, embeddings, _tenant, store = backend
    await service.index("demo")
    captured = store.require_active("demo")
    corpus = FrozenCorpus(schema_version=1, corpus_version="fixture", embedding_model=store.config.embedding_model,
                          embedding_dimensions=2, chunk_size=120, chunk_overlap=10, snapshots={"demo": captured.prepared})
    monkeypatch.setattr(settings, "chunk_size", 120)
    monkeypatch.setattr(settings, "chunk_overlap", 10)
    monkeypatch.setattr("app.dependencies.init_pinecone", AsyncMock(return_value=index))
    monkeypatch.setattr("app.dependencies.init_embedding_model", lambda: embeddings)
    monkeypatch.setattr("app.dependencies.init_reranker", ReverseReranker)
    llm = StructuredLLM("Stubování nehodnotí kvalitu.")
    monkeypatch.setattr("app.dependencies.init_llm", lambda: llm)
    runner, versions = await live_runner(corpus, k=5, namespaces=[captured.manifest.namespace], call_budget=4,
                                        mode="hybrid_rerank")
    case = EvaluationCase(case_id="fixture", split="development", scenario_group="fixture", tenant_id="demo",
                          query="doprava", tags=[], answerable=False, reference_answer="fixture", evidence=[])
    row = await runner(case)
    assert row["error"] is None and row["provider_calls"] == 4 and row["provider_usage"]["rerank_units"] == 2
    assert row["provider_usage"]["llm_tokens"]["total_tokens"] == 14 and row["provider_usage"]["embedding_tokens"] is None
    assert row["retrieved_chunk_ids"] == row["retrieval_diagnostics"]["retrieved_chunk_ids"]
    assert versions["retrieval_config"]["mode"] == "hybrid_rerank"
    assert (await runner(case))["error"] == "EvaluationError"


@pytest.mark.asyncio
async def test_runtime_mode_cache_and_same_generation_for_both_branches(backend):
    service, index, embeddings, tenant, store = backend
    await service.index("demo")
    old = store.require_active("demo")
    observations, reranker = [], ReverseReranker()
    rag = RagService(index, embeddings, StructuredLLM("Stub"), str(tenant.parents[1]), 120, 10,
                     store=store, retrieval_config=RetrievalConfig(), reranker=reranker, retrieval_observer=observations.append)
    request = QueryRequest(tenant_id="demo", query="dopravě", session_id="fixture")
    await rag.process_query(request)
    rag.retrieval_config = RetrievalConfig(mode="hybrid_rerank")
    started, release = asyncio.Event(), asyncio.Event()

    async def blocked(_question):
        started.set()
        await release.wait()
        return [0.1, 0.2]

    embeddings.aembed_query.side_effect = blocked
    task = asyncio.create_task(rag.process_query(request))
    await started.wait()
    (tenant / "source.txt").write_text("Nová informace pouze o servisu.")
    await service.index("demo")
    release.set()
    response = await task
    assert response.generation_id == old.manifest.generation_id and len(observations) == 2
    assert observations[-1]["generation_id"] == old.manifest.generation_id
    assert observations[-1]["lexical_chunk_ids"] == [chunk.chunk_id for chunk in old.prepared.chunks]
    assert index.queries[-1] == old.manifest.namespace and reranker.inputs


@pytest.mark.asyncio
@pytest.mark.parametrize("failure,status", [(RetrievalError("Reranker returned invalid results"), 503),
                                          (TimeoutError(), 504)])
async def test_rerank_failure_has_explicit_http_error_without_answer(failure, status):
    from app.main import app

    app.state.rag_service = Mock(process_query=AsyncMock(side_effect=failure))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://offline") as client:
        response = await client.post("/rag/query", headers={"Authorization": f"Bearer {settings.rag_service_token}"},
                                     json={"tenant_id": "demo", "query": "otázka", "session_id": "fixture"})
    assert response.status_code == status and "error" in response.json() and "text" not in response.json()


@pytest.mark.asyncio
async def test_offline_chunking_candidate_freezes_and_remaps_without_overwriting_defaults(tmp_path, monkeypatch):
    from evals.cli import parser, run
    from evals.mapping import validate_mapping

    data = Path(__file__).resolve().parents[1] / "evals"
    before = {name: hashlib.sha256((data / name).read_bytes()).hexdigest() for name in ("frozen.json", "mapping.json")}
    (tmp_path / "atelier.json").write_text('{"id":"atelier","enabled":true}')
    monkeypatch.setattr("evals.cli.deny_network", lambda: None)  # Autouse fixture already denies sockets.
    output = tmp_path / "candidate.json"
    args = parser().parse_args(["freeze", "--chunk-size", "128", "--chunk-overlap", "16", "--output", str(output)])
    result = await run(args)
    corpus = FrozenCorpus.model_validate_json(output.read_bytes())
    mapping = Mapping.model_validate_json(output.with_suffix(".mapping.json").read_bytes())
    dataset = Dataset.model_validate_json((data / "dataset.json").read_bytes())
    validate_mapping(dataset, corpus, mapping)
    assert result["status"] == "FROZEN_OFFLINE" and corpus.chunk_size == 128 and corpus.chunk_overlap == 16
    assert all(hashlib.sha256((data / name).read_bytes()).hexdigest() == digest for name, digest in before.items())
    with pytest.raises(EvaluationError, match="explicit --output"):
        await run(parser().parse_args(["freeze", "--chunk-size", "128"]))
    with pytest.raises(EvaluationError, match="preserve"):
        await run(parser().parse_args(["freeze", "--chunk-size", "128", "--output", str(data / "frozen.json")]))
