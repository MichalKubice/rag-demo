import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from answer_fixtures import StructuredLLM
from pydantic import ValidationError

from app.config import settings
from app.dependencies import init_embedding_model, init_llm, init_pinecone
from app.main import app
from app.models.requests import QueryRequest
from app.models.responses import QueryResponse, StatusResponse
from app.services.rag_service import RagService
from app.services.retrieval import build_rag_chain

FIXTURES = Path(__file__).resolve().parents[2] / "api/tests/fixtures/contracts"
AUTH = {"Authorization": "Bearer service-offline-fixture", "X-Request-Id": "offline-request"}
BODY = {"tenant_id": "demo", "query": "vrácení", "session_id": "s1"}


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text())


@pytest.fixture
def service():
    service = Mock()
    service.process_query = AsyncMock(return_value=QueryResponse.model_validate(fixture("query-response")))
    service.get_index_status = AsyncMock(return_value=StatusResponse.model_validate(fixture("status-response")))
    service.invalidate_cache = AsyncMock()
    app.state.rag_service = service
    return service


@pytest.mark.asyncio
async def test_authenticated_query_and_status_use_shared_fixtures(service):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://offline") as client:
        response = await client.post("/rag/query", headers=AUTH, json=BODY)
        assert response.status_code == 200
        assert response.json() == {**fixture("query-response"), "link_url": None}
        assert (await client.get("/rag/status/demo", headers=AUTH)).json() == fixture("status-response")
        assert (await client.post("/rag/cache/demo/invalidate", headers=AUTH)).json() == fixture("cache-response")
        service.invalidate_cache.assert_awaited_once_with("demo")


@pytest.mark.asyncio
async def test_authentication_runs_before_body_or_tenant_access(service):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://offline") as client:
        response = await client.post("/rag/query", content="{", headers={"Content-Type": "application/json"})
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert response.json()["error"]["code"] == "UNAUTHORIZED"
        service.process_query.assert_not_called()


@pytest.mark.asyncio
async def test_disabled_tenant_and_public_mutations_are_blocked(service, isolated_contract, monkeypatch):
    (isolated_contract / "demo.json").write_text('{"id":"demo","enabled":false}')
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://offline") as client:
        assert (await client.post("/rag/query", headers=AUTH, json=BODY)).status_code == 403
        service.process_query.assert_not_called()
        monkeypatch.setattr(settings, "public_mode", False)
        assert (await client.post("/rag/index/demo", headers=AUTH)).status_code == 404
        monkeypatch.setattr(settings, "public_mode", True)
        response = await client.post("/rag/index/missing", headers=AUTH)
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.asyncio
async def test_validation_error_envelope_body_limits_and_future_history(service):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://offline") as client:
        for body in [{**BODY, "tenant_id": "demo\n"}, {**BODY, "history": [{"role": "system", "content": "hi"}]},
                     {**BODY, "settings": {"top_k": 41}}, {**BODY, "settings": {"top_k": 0}}]:
            response = await client.post("/rag/query", headers=AUTH, json=body)
            assert response.status_code == 400
            assert response.json()["error"]["request_id"] == "offline-request"
        malformed = await client.post("/rag/query", content="{", headers={**AUTH, "Content-Type": "application/json"})
        assert malformed.status_code == 400
        large = await client.post("/rag/query", headers=AUTH, content="x" * 65537)
        assert large.status_code == 413
        service.process_query.assert_not_called()


@pytest.mark.asyncio
async def test_query_timeout_cancels_inference_and_hides_provider_failures(service, monkeypatch):
    cancelled = asyncio.Event()

    async def blocked(_request):
        try:
            await asyncio.sleep(1)
        finally:
            cancelled.set()

    monkeypatch.setattr(settings, "query_timeout_s", 0.02)
    service.process_query.side_effect = blocked
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://offline") as client:
        response = await client.post("/rag/query", headers=AUTH, json=BODY)
        assert response.status_code == 504
        assert cancelled.is_set()
        service.process_query.side_effect = RuntimeError("provider-secret-fixture")
        response = await client.post("/rag/query", headers=AUTH, json=BODY)
        assert response.status_code == 502
        assert "provider-secret" not in response.text
        service.process_query.side_effect = httpx.ReadTimeout("offline timeout")
        response = await client.post("/rag/query", headers=AUTH, json=BODY)
        assert response.status_code == 504


@pytest.mark.asyncio
async def test_tenant_policy_is_checked_before_cached_response(isolated_contract):
    from types import SimpleNamespace
    store = Mock()
    store.require_active.return_value = SimpleNamespace(manifest=SimpleNamespace(generation_id="fixture"))
    service = RagService(Mock(), Mock(), Mock(), str(isolated_contract), 500, 100, store=store)
    req = QueryRequest.model_validate(BODY)
    response = QueryResponse.model_validate(fixture("query-response")).model_copy(update={"generation_id": "fixture"})
    service._cache.set("demo", "fixture", req.query, response, version=service._request_version(req, service.retrieval_config))
    assert (await service.process_query(req)).response_source == "rag"
    (isolated_contract / "demo.json").write_text('{"id":"demo","enabled":false}')
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        await service.process_query(req)
    assert error.value.status_code == 403


@pytest.mark.asyncio
async def test_provider_sdk_configuration_and_retrieval_transport_bounds():
    embedding = init_embedding_model()
    llm = init_llm()
    index = await init_pinecone()
    assert embedding.request_timeout == llm.request_timeout == settings.provider_timeout_s
    assert embedding.max_retries == llm.max_retries == 0
    requests = []

    async def transport(request):
        requests.append(request)
        return httpx.Response(200, json={"matches": []})

    original_client = httpx.AsyncClient
    from unittest.mock import patch
    with patch("app.services.pinecone_client.httpx.AsyncClient",
               side_effect=lambda **kwargs: original_client(transport=httpx.MockTransport(transport), **kwargs)):
        await index.query(vector=[0.1], top_k=1, namespace="demo", include_metadata=True)
    assert json.loads(requests[0].content) == {"vector": [0.1], "topK": 1, "namespace": "demo", "includeMetadata": True}
    assert requests[0].headers["Api-Key"] == settings.pinecone_api_key
    assert requests[0].extensions["timeout"]["read"] == settings.provider_timeout_s
    embeddings = Mock()
    embeddings.aembed_query = AsyncMock(return_value=[0.1])
    bounded_index = Mock()
    bounded_index.query = AsyncMock(return_value= {"matches": [{"id": "actual-id", "metadata": {"text": "source passage",
        "source_file": "doc.md", "section_path": "Section", "custom_metadata": "preserved"}}]})
    chain = build_rag_chain("demo", embeddings=embeddings, llm=StructuredLLM("answer"),
                            index=bounded_index, top_k=5, prompt=RagService(Mock(), Mock(), Mock(), "", 500, 100)._prompt)
    result = await chain.ainvoke({"question": "query"})
    assert result["documents"][0].metadata["custom_metadata"] == "preserved"
    bounded_index.query.assert_awaited_once()
    assert bounded_index.query.call_args.kwargs["namespace"] == "demo"
    assert result["documents"][0].page_content == "source passage"


def test_strict_response_rejects_fabricated_confidence():
    with pytest.raises(ValidationError):
        QueryResponse.model_validate({**fixture("query-response"), "confidence": 0.5})
