import asyncio
import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from answer_fixtures import StructuredLLM
from generation_fixtures import MemoryIndex

from app.config import settings
from app.models.generations import GenerationError
from app.models.requests import QueryRequest
from app.services.generation_store import GenerationStore, current_generation_config
from app.services.ingestion import IngestionService
from app.services.pinecone_client import PineconeIndex, request_json
from app.services.rag_service import RagService


@pytest.fixture
def backend(tmp_path, isolated_contract, monkeypatch):
    monkeypatch.setattr(settings, "embedding_dimensions", 2)
    monkeypatch.setattr(settings, "freshness_timeout_s", 0.03)
    monkeypatch.setattr(settings, "freshness_poll_s", 0.001)
    source_root = tmp_path / "sources"
    tenant = source_root / "demo"
    tenant.mkdir(parents=True)
    (tenant / "sources.json").write_text('{"schema_version":1,"sources":[{"kind":"text","path":"source.txt"}]}')
    (tenant / "source.txt").write_text("Původní citovatelná informace o dopravě.")
    index = MemoryIndex()
    embeddings = Mock(aembed_documents=AsyncMock(side_effect=lambda texts: [[0.1, 0.2] for _ in texts]),
                      aembed_query=AsyncMock(return_value=[0.1, 0.2]))
    store = GenerationStore(settings.state_root, current_generation_config(120, 10))
    service = IngestionService(index, embeddings, str(isolated_contract), 120, 10, str(source_root), store)
    return service, index, embeddings, tenant, store


@pytest.mark.asyncio
async def test_publish_noop_restart_and_server_reload_without_restart(backend):
    service, index, embeddings, tenant, store = backend
    result = await service.index("demo")
    assert result["changed"] and result["compatible"] and result["status"] == "READY"
    old = store.require_active("demo")
    writes = index.write_calls
    assert not (await service.index("demo"))["changed"]
    assert index.write_calls == writes and embeddings.aembed_documents.await_count == 1
    restarted = GenerationStore(str(store.root), store.config)
    assert restarted.require_active("demo") == old
    rag = RagService(index, embeddings, StructuredLLM("ověřená odpověď"),
                     str(tenant.parents[1]), 120, 10, store=restarted)
    request = QueryRequest(tenant_id="demo", query="doprava", session_id="s1")
    first = await rag.process_query(request)
    assert first.generation_id == old.manifest.generation_id and first.citations[0].chunk_id
    (tenant / "source.txt").write_text("Nová původní informace o dopravě.")
    await service.index("demo")
    second = await rag.process_query(request)
    assert second.generation_id != first.generation_id
    assert "Nová původní" in second.citations[0].snippet
    assert old.manifest.namespace in index.vectors
    assert len(set(index.queries)) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["fail_upsert", "missing_id", "fail_query", "old_lsn"])
async def test_failure_and_visibility_timeout_preserve_previous_pointer(backend, failure):
    service, index, _embeddings, tenant, store = backend
    await service.index("demo")
    pointer = (store.tenant_path("demo") / "active.json").read_bytes()
    (tenant / "source.txt").write_text("Změněný obsah nesmí zničit aktivní generaci.")
    if failure == "old_lsn":
        index.visible_lsn = 0
    else:
        setattr(index, failure, True)
    with pytest.raises((RuntimeError, GenerationError)):
        await service.index("demo")
    assert (store.tenant_path("demo") / "active.json").read_bytes() == pointer
    assert GenerationStore(str(store.root), store.config).status("demo").status == "READY"


@pytest.mark.asyncio
async def test_incomplete_import_and_cancelled_write_never_publish(backend):
    service, index, embeddings, tenant, store = backend
    await service.index("demo")
    previous = store.require_active("demo").manifest.generation_id
    (tenant / "sources.json").write_text('{"schema_version":1,"sources":[{"kind":"text","path":"source.txt"},'
                                         '{"kind":"text","path":"missing.txt"}]}')
    from app.models.sources import SourceImportError
    with pytest.raises(SourceImportError):
        await service.index("demo")
    assert index.write_calls == 1 and embeddings.aembed_documents.await_count == 1
    (tenant / "sources.json").write_text('{"schema_version":1,"sources":[{"kind":"text","path":"source.txt"}]}')
    (tenant / "source.txt").write_text("Nový obsah.")
    started = asyncio.Event()

    async def blocked(**kwargs):
        started.set()
        await asyncio.sleep(60)

    index.upsert = blocked
    task = asyncio.create_task(service.index("demo"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert store.require_active("demo").manifest.generation_id == previous
    with store.index_lock():
        pass


@pytest.mark.asyncio
async def test_configuration_change_and_restore_gate(backend):
    service, index, _embeddings, tenant, store = backend
    await service.index("demo")
    old_id = store.require_active("demo").manifest.generation_id
    (tenant / "source.txt").write_text("Druhá generace zdroje.")
    await service.index("demo")
    changed_config = store.config.model_copy(update={"embedding_model": "text-embedding-3-large"})
    changed = GenerationStore(str(store.root), changed_config)
    assert changed.status("demo").status == "ERROR" and not changed.status("demo").compatible
    with pytest.raises(GenerationError, match="configuration differs"):
        changed.require_active("demo")
    other = IngestionService(index, service._embeddings, str(tenant.parents[1]), 120, 10, store=changed)
    with pytest.raises(GenerationError, match="configuration differs"):
        await other.restore("demo", old_id)
    await service.restore("demo", old_id)
    assert GenerationStore(str(store.root), store.config).require_active("demo").manifest.generation_id == old_id


@pytest.mark.asyncio
async def test_startup_and_query_reject_incompatible_manifest_before_cached_answer(backend, monkeypatch):
    from app.main import app
    service, index, embeddings, _tenant, store = backend
    await service.index("demo")
    monkeypatch.setattr(settings, "chunk_size", 120)
    monkeypatch.setattr(settings, "chunk_overlap", 10)
    monkeypatch.setattr("app.main.init_pinecone", AsyncMock(return_value=index))
    monkeypatch.setattr("app.main.init_embedding_model", lambda: embeddings)
    monkeypatch.setattr("app.main.init_llm", lambda: StructuredLLM("odpověď"))
    request = QueryRequest(tenant_id="demo", query="doprava", session_id="s1")
    async with app.router.lifespan_context(app):
        assert (await app.state.rag_service.get_index_status("demo")).status == "READY"
        await app.state.rag_service.process_query(request)
    monkeypatch.setattr(settings, "embedding_model", "text-embedding-3-large")
    async with app.router.lifespan_context(app):
        assert (await app.state.rag_service.get_index_status("demo")).status == "ERROR"
        with pytest.raises(GenerationError, match="configuration differs"):
            await app.state.rag_service.process_query(request)
    assert embeddings.aembed_query.await_count == 1
    assert store.status("demo").status == "READY"


@pytest.mark.asyncio
async def test_missing_lsn_invalid_embeddings_and_pointer_write_failure_keep_old(backend, monkeypatch):
    from app.services import generation_store
    from app.services.pinecone_client import PineconeResponse
    service, index, embeddings, tenant, store = backend
    await service.index("demo")
    old_pointer = (store.tenant_path("demo") / "active.json").read_bytes()
    (tenant / "source.txt").write_text("Nový obsah vyžaduje úplné ověření.")
    embeddings.aembed_documents.side_effect = lambda texts: [[0.1] for _ in texts]
    with pytest.raises(GenerationError, match="invalid dimensions"):
        await service.index("demo")
    assert index.write_calls == 1
    embeddings.aembed_documents.side_effect = lambda texts: [[0.1, 0.2] for _ in texts]
    upsert = index.upsert

    async def missing_lsn(**kwargs):
        response = await upsert(**kwargs)
        return PineconeResponse(response.body, {})

    index.upsert = missing_lsn
    with pytest.raises(GenerationError, match="freshness LSN"):
        await service.index("demo")
    index.upsert = upsert
    write = generation_store.durable_write

    def fail_pointer(path, content):
        if path.name == "active.json":
            raise OSError("offline disk error")
        write(path, content)

    monkeypatch.setattr(generation_store, "durable_write", fail_pointer)
    with pytest.raises(OSError):
        await service.index("demo")
    assert (store.tenant_path("demo") / "active.json").read_bytes() == old_pointer


@pytest.mark.asyncio
async def test_restore_and_noop_detect_lost_vectors_and_explicit_rebuild_recovers(backend):
    service, index, _embeddings, _tenant, store = backend
    await service.index("demo")
    old = store.require_active("demo")
    index.vectors[old.manifest.namespace] = {}
    with pytest.raises(GenerationError, match="queryable"):
        await service.restore("demo", old.manifest.generation_id)
    with pytest.raises(GenerationError, match="queryable"):
        await service.index("demo")
    recovered = await service.index("demo", rebuild=True)
    assert recovered["changed"] and recovered["generation_id"] != old.manifest.generation_id
    assert old.manifest.namespace in index.vectors


@pytest.mark.asyncio
async def test_one_query_retains_old_generation_during_pointer_switch(backend):
    service, index, embeddings, tenant, store = backend
    await service.index("demo")
    old = store.require_active("demo")
    switched = False

    async def embedding(_question):
        nonlocal switched
        if not switched:
            (tenant / "source.txt").write_text("Nový text pro následující dotaz.")
            await service.index("demo")
            switched = True
        return [0.1, 0.2]

    embeddings.aembed_query.side_effect = embedding
    rag = RagService(index, embeddings, StructuredLLM("odpověď"), str(tenant.parents[1]),
                     120, 10, store=store)
    request = QueryRequest(tenant_id="demo", query="doprava", session_id="s1")
    first = await rag.process_query(request)
    assert first.generation_id == old.manifest.generation_id
    assert index.queries[0] == old.manifest.namespace
    second = await rag.process_query(request)
    assert second.generation_id != first.generation_id


def child_cli(args, cwd, extra=None):
    project = str(Path(__file__).resolve().parents[1])
    code = ('import socket,sys; '
            'socket.socket.connect=lambda *a,**k: (_ for _ in ()).throw(AssertionError("network forbidden")); '
            'from app.cli import main; sys.exit(main())')
    environment = {**os.environ, "PYTHONPATH": project, "TENANT_DATA_DIR": str(cwd),
                   "STATE_ROOT": str(cwd / "state"), "EMBEDDING_DIMENSIONS": "2", **(extra or {})}
    return subprocess.run([sys.executable, "-c", code, *args], cwd=cwd, env=environment,
                          capture_output=True, text=True, timeout=10)


def test_cli_help_status_validation_and_real_process_lock(tmp_path, backend):
    _service, _index, _embeddings, _tenant, store = backend
    assert child_cli(["--help"], tmp_path).returncode == 0
    assert child_cli(["index"], tmp_path).returncode == 2
    result = child_cli(["status", "--tenant", "demo"], tmp_path)
    assert result.returncode == 0 and json.loads(result.stdout)["status"] == "EMPTY"
    assert child_cli(["index", "--tenant", "unknown"], tmp_path).returncode == 2
    assert child_cli(["status", "--tenant", "demo"], tmp_path,
                     {"EMBEDDING_MODEL": "unsupported-offline-model"}).returncode == 2
    with store.index_lock():
        result = child_cli(["index", "--tenant", "demo"], tmp_path)
    assert result.returncode == 3 and "INDEX_LOCKED" in result.stderr


def test_cli_ctrl_c_and_process_death_release_lock_without_pointer_change(tmp_path, backend):
    _service, _index, _embeddings, _tenant, store = backend
    project = str(Path(__file__).resolve().parents[1])
    code = '''import asyncio, sys
from app import cli
from app.services.generation_store import GenerationStore, current_generation_config
state = sys.argv[1]
async def blocked(args):
    store = GenerationStore(state, current_generation_config(120, 10))
    with store.index_lock():
        print("locked", flush=True)
        await asyncio.sleep(60)
cli.run = blocked
sys.argv = ["rag-index", "index", "--tenant", "demo"]
sys.exit(cli.main())
'''
    environment = {**os.environ, "PYTHONPATH": project}
    for death_signal in (signal.SIGINT, signal.SIGTERM):
        process = subprocess.Popen([sys.executable, "-c", code, str(store.root)], cwd=tmp_path,
                                   env=environment, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            assert process.stdout.readline().strip() == "locked"
            process.send_signal(death_signal)
            _out, error = process.communicate(timeout=5)
            assert process.returncode == (130 if death_signal == signal.SIGINT else -signal.SIGTERM), error
            with store.index_lock():
                pass
            assert not (store.tenant_path("demo") / "active.json").exists()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


@pytest.mark.asyncio
async def test_rest_headers_parameters_and_json_adapter(monkeypatch):
    requests = []

    async def transport(request):
        requests.append(request)
        return httpx.Response(200, headers={"x-pinecone-request-lsn": "9"}, json={"upsertedCount": 1})

    original = httpx.AsyncClient
    monkeypatch.setattr("app.services.pinecone_client.httpx.AsyncClient",
                        lambda **kwargs: original(transport=httpx.MockTransport(transport), **kwargs))
    index = PineconeIndex(host="offline-index.example", api_key="offline", timeout_s=0.1)
    response = await index.upsert(vectors=[{"id": "chunk", "values": [0.1]}], namespace="generation")
    assert response.headers["x-pinecone-request-lsn"] == "9"
    assert await request_json("POST", index.host, api_key="offline", timeout_s=0.1) == {"upsertedCount": 1}
    await index.fetch(ids=["a", "b"], namespace="generation")
    assert requests[-1].url.params.get_list("ids") == ["a", "b"]
    assert requests[-1].headers["X-Pinecone-API-Version"] == "2025-10"
