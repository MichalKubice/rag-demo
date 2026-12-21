from unittest.mock import Mock

import httpx
import pytest
from answer_fixtures import StructuredLLM
from test_generations import backend as backend

from app.config import settings
from app.main import app
from app.services.rag_service import RagService

AUTH = {"Authorization": "Bearer service-offline-fixture"}


async def ready(backend):
    ingestion, index, embeddings, source, store = backend
    await ingestion.index("demo")
    app.state.rag_service = RagService(index, embeddings, StructuredLLM(), settings.tenant_data_dir, 120, 10, store=store)
    snapshot = store.require_active("demo")
    document = snapshot.prepared.sources[0]
    chunk = snapshot.prepared.chunks[0]
    params = {"generationId": snapshot.manifest.generation_id, "sourceVersion": document.source_version,
              "chunkId": chunk.chunk_id}
    return source, store, document, chunk, params


@pytest.mark.asyncio
async def test_published_originals_ignore_unindexed_files_and_capture_once(backend):
    source, store, document, chunk, params = await ready(backend)
    (source / "source.txt").write_text("Nepublikovaný změněný soubor.")
    require = store.require_active
    store.require_active = Mock(side_effect=require)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://offline") as client:
        listing = await client.get("/rag/sources/demo", headers=AUTH)
        assert listing.status_code == 200 and listing.headers["cache-control"] == "no-store"
        assert set(listing.json()["sources"][0]) == {"source_id", "source_version", "kind", "title", "source_file", "url"}
        store.require_active.reset_mock()
        detail = await client.get(f"/rag/sources/demo/{document.source_id}", headers=AUTH, params=params)
        assert detail.status_code == 200 and store.require_active.call_count == 1
        body = detail.json()
        assert body["citation_passage"]["text"] == chunk.original_text
        assert body["passages"][0]["text"] == document.passages[0].original_text
        assert "Nepublikovaný" not in detail.text and "embedding" not in detail.text and "address" not in detail.text


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["generation", "version", "source", "chunk", "tenant"])
async def test_stale_foreign_or_unpublished_evidence_is_404(backend, change, isolated_contract):
    _source, _store, document, _chunk, params = await ready(backend)
    source_id, tenant_id = document.source_id, "demo"
    if change == "generation":
        params["generationId"] = "0" * 32
    elif change == "version":
        params["sourceVersion"] = "0" * 64
    elif change == "source":
        source_id = "source-" + "0" * 64
    elif change == "chunk":
        params["chunkId"] = "chunk-" + "0" * 64
    else:
        tenant_id = "other"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://offline") as client:
        response = await client.get(f"/rag/sources/{tenant_id}/{source_id}", headers=AUTH, params=params)
        assert response.status_code == 404 and response.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
async def test_query_schema_auth_disabled_and_unready_gates(backend, isolated_contract):
    _source, _store, document, _chunk, params = await ready(backend)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://offline") as client:
        assert (await client.get("/rag/sources/demo")).status_code == 401
        for query in [[], list(params.items()) + [("unknown", "value")],
                      list(params.items()) + [("generationId", params["generationId"])]]:
            response = await client.get(f"/rag/sources/demo/{document.source_id}", headers=AUTH, params=query)
            assert response.status_code == 400 and response.headers["cache-control"] == "no-store"
        (isolated_contract / "atelier.json").write_text('{"id":"atelier","enabled":true}')
        assert (await client.get("/rag/sources/atelier", headers=AUTH)).status_code == 503
        (isolated_contract / "demo.json").write_text('{"id":"demo","enabled":false}')
        response = await client.get("/rag/sources/demo", headers=AUTH)
        assert response.status_code == 403 and response.headers["cache-control"] == "no-store"
