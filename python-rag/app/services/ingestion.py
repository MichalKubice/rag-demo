import hashlib
import math
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.config import settings
from app.models.generations import GenerationError, GenerationManifest
from app.models.responses import StatusResponse
from app.models.sources import PreparedImport
from app.services.generation_store import GenerationStore, content_fingerprint, current_generation_config
from app.services.index_readiness import response_lsn, verify_index, verify_visibility
from app.services.source_chunking import SourceChunker
from app.services.source_import import prepare_sources
from app.validators import load_enabled_tenant


class IngestionService:
    def __init__(self, index, embeddings, data_dir: str, chunk_size: int, chunk_overlap: int,
                 source_root: str | None = None, store: GenerationStore | None = None):
        self._index = index
        self._embeddings = embeddings
        self._data_dir = Path(data_dir)
        self._source_root = Path(source_root or settings.source_root)
        self._chunker = SourceChunker(model=settings.embedding_model, max_tokens=chunk_size, overlap_tokens=chunk_overlap)
        self.store = store or GenerationStore(settings.state_root, current_generation_config(chunk_size, chunk_overlap))

    async def prepare(self, tenant_id: str) -> PreparedImport:
        return await prepare_sources(tenant_id, source_root=self._source_root, data_dir=self._data_dir, chunker=self._chunker)

    async def index(self, tenant_id: str, *, rebuild: bool = False) -> dict:
        with self.store.index_lock():
            prepared = await self.prepare(tenant_id)
            fingerprint = content_fingerprint(prepared, self.store.config)
            active = self.store.load(tenant_id)
            host = await verify_index(self._index, self.store.config)
            if active and active.manifest.input_fingerprint == fingerprint and not rebuild:
                self.store.require_compatible(active, index_host=self._index.host)
                await verify_visibility(self._index, active, timeout_s=settings.freshness_timeout_s,
                                        poll_s=settings.freshness_poll_s)
                return {"changed": False, **self.store.status(tenant_id, index_host=self._index.host).model_dump()}
            snapshot = await self._build(prepared, fingerprint, host)
            await verify_visibility(self._index, snapshot, timeout_s=settings.freshness_timeout_s,
                                    poll_s=settings.freshness_poll_s)
            self.store.publish(snapshot)
            return {"changed": True, **self.store.status(tenant_id, index_host=host).model_dump()}

    async def _build(self, prepared: PreparedImport, fingerprint: str, host: str):
        generation_id = uuid4().hex
        namespace = f"{self.store.config.deployment_id}:{prepared.tenant_id}:{generation_id}"
        probe = None
        last_lsn = 0
        for offset in range(0, len(prepared.chunks), 100):
            chunks = prepared.chunks[offset:offset + 100]
            vectors = await self._embeddings.aembed_documents([chunk.embedding_text for chunk in chunks])
            if len(vectors) != len(chunks):
                raise GenerationError("EMBEDDING_INVALID", "Embedding response has an incorrect vector count")
            items = []
            for chunk, vector in zip(chunks, vectors, strict=True):
                if (len(vector) != self.store.config.embedding_dimensions
                        or any(not isinstance(value, (int, float)) or isinstance(value, bool)
                               or not math.isfinite(value) for value in vector)):
                    raise GenerationError("EMBEDDING_INVALID", "Embedding response has invalid dimensions or values")
                metadata = {key: value for key, value in chunk.model_dump().items()
                            if value is not None and key not in ("embedding_text", "original_text")}
                items.append({"id": chunk.chunk_id, "values": vector,
                              "metadata": {**metadata, "text": chunk.original_text, "snippet": chunk.original_text,
                                           "generation_id": generation_id, "tenant_id": prepared.tenant_id}})
            probe = probe or vectors[0]
            response = await self._index.upsert(vectors=items, namespace=namespace)
            if response.body.get("upsertedCount") != len(items):
                raise GenerationError("UPSERT_INCOMPLETE", "Pinecone did not acknowledge every vector")
            last_lsn = max(last_lsn, response_lsn(response.headers, "x-pinecone-request-lsn"))
        manifest = GenerationManifest(
            schema_version=1, tenant_id=prepared.tenant_id, generation_id=generation_id, namespace=namespace,
            config=self.store.config, index_host=host, input_fingerprint=fingerprint,
            snapshot_sha256=hashlib.sha256(prepared.model_dump_json().encode()).hexdigest(),
            documents_count=len(prepared.sources), chunks_count=len(prepared.chunks),
            indexed_at=datetime.now(timezone.utc).isoformat(), last_write_lsn=last_lsn, probe_vector=probe,
        )
        return self.store.stage(manifest, prepared)

    async def restore(self, tenant_id: str, generation_id: str) -> StatusResponse:
        load_enabled_tenant(tenant_id, str(self._data_dir))
        with self.store.index_lock():
            snapshot = self.store.load(tenant_id, generation_id)
            self.store.require_compatible(snapshot, index_host=self._index.host)
            await verify_index(self._index, self.store.config)
            await verify_visibility(self._index, snapshot, timeout_s=settings.freshness_timeout_s,
                                    poll_s=settings.freshness_poll_s)
            self.store.publish(snapshot)
            return self.store.status(tenant_id, index_host=self._index.host)
