import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from app.capacity import capacity
from app.config import settings
from app.main import app, application, lifespan
from app.models.responses import QueryResponse
from app.runtime import SafeFormatter, local_ready

AUTH = {"Authorization": "Bearer service-offline-fixture"}
BODY = {"tenant_id": "demo", "query": "fixture", "session_id": "fixture"}


@pytest.mark.asyncio
async def test_five_active_queries_and_cancellation_await_before_release(monkeypatch):
    entered = asyncio.Event()
    releasing = asyncio.Event()
    calls = 0

    async def process(_request):
        nonlocal calls
        calls += 1
        if calls == 5:
            entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            await releasing.wait()

    monkeypatch.setattr(app.state, "rag_service", SimpleNamespace(process_query=process), raising=False)
    monkeypatch.setattr(settings, "query_timeout_s", 0.2)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://offline") as client:
        tasks = [asyncio.create_task(client.post("/rag/query", headers=AUTH, json=BODY)) for _ in range(5)]
        try:
            await asyncio.wait_for(entered.wait(), 0.1)
            denied = await client.post("/rag/query", headers=AUTH, json=BODY)
            assert denied.status_code == 503 and denied.headers["retry-after"] == "1"
            assert calls == 5 and capacity.active == 5
            tasks[0].cancel()
            await asyncio.sleep(0.01)
            tasks[0].cancel()
            await asyncio.sleep(0.01)
            assert capacity.active == 5
            assert (await client.post("/rag/query", headers=AUTH, json=BODY)).status_code == 503
        finally:
            releasing.set()
            await asyncio.gather(*tasks, return_exceptions=True)
        assert capacity.active == 0

        async def successful(_request):
            return QueryResponse(text="fixture", type="text", citations=[], generation_id=None,
                                 insufficient_evidence=True, response_source="fallback")
        app.state.rag_service = SimpleNamespace(process_query=successful)
        assert (await client.post("/rag/query", headers=AUTH, json=BODY)).status_code == 200


@pytest.mark.asyncio
async def test_missing_provider_startup_is_local_and_not_mock(monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", "")
    discover = Mock(side_effect=AssertionError("Provider initialization is forbidden"))
    monkeypatch.setattr("app.main.init_pinecone", discover)
    async with lifespan(app):
        assert app.state.rag_service is None
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=application), base_url="http://offline") as client:
            assert (await client.get("/health")).status_code == 200
            ready = await client.get("/rag/ready", headers=AUTH)
            assert ready.status_code == 503 and ready.headers["cache-control"] == "no-store"
            assert (await client.post("/rag/query", headers=AUTH, json=BODY)).status_code == 503
    discover.assert_not_called()


def test_local_readiness_requires_fresh_policy_and_compatible_active(monkeypatch, isolated_contract):
    store = Mock()
    store.status.return_value = SimpleNamespace(status="READY")
    local = SimpleNamespace(state=SimpleNamespace(rag_service=SimpleNamespace(store=store,
                            _index=SimpleNamespace(host=settings.pinecone_host)), tokenizers_ready=True))
    assert local_ready(local)
    store.status.assert_called_once_with("demo", index_host=settings.pinecone_host)
    store.status.return_value = SimpleNamespace(status="ERROR")
    assert not local_ready(local)
    (isolated_contract / "demo.json").write_text('{"id":"demo","enabled":false}')
    assert not local_ready(local)
    monkeypatch.setattr(settings, "pinecone_host", None)
    assert not local_ready(local)


@pytest.mark.asyncio
async def test_outer_boundary_contains_post_response_exception_and_no_raw_logging():
    marker = "secret-query-provider-url-marker"

    async def failing(_scope, _receive, send):
        await send({"type": "http.response.start", "status": 500, "headers": []})
        await send({"type": "http.response.body", "body": b"safe"})
        raise RuntimeError(marker)

    from app.runtime import SafeApplication
    messages = []

    async def send(message):
        messages.append(message)

    await SafeApplication(failing)({"type": "http", "state": {"request_id": "fixture"}}, None, send)
    assert len(messages) == 2
    record = logging.LogRecord("httpx", logging.ERROR, "", 0, marker, (), (RuntimeError, RuntimeError(marker), None))
    assert marker not in SafeFormatter().format(record)
