import fcntl
import hashlib
import os
import stat
import sys
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from app.config import settings
from app.models.generations import ActiveGeneration, GenerationConfig, GenerationError, GenerationManifest, GenerationSnapshot
from app.models.responses import StatusResponse
from app.models.sources import PreparedImport, SourceImportError
from app.services.source_chunking import SourceChunker
from app.services.source_import import PARSER_VERSION, read_file
from app.validators import is_tenant_id


def current_generation_config(chunk_size: int, chunk_overlap: int) -> GenerationConfig:
    chunker = SourceChunker(model=settings.embedding_model, max_tokens=chunk_size, overlap_tokens=chunk_overlap)
    return GenerationConfig(deployment_id=settings.deployment_id, embedding_model=settings.embedding_model,
                            embedding_dimensions=settings.embedding_dimensions, index_name=settings.index_name,
                            metric=settings.index_metric, python_runtime=f"{sys.version_info.major}.{sys.version_info.minor}",
                            parser_version=PARSER_VERSION, chunking_version=chunker.version)


def content_fingerprint(prepared: PreparedImport, config: GenerationConfig) -> str:
    return hashlib.sha256((prepared.model_dump_json() + config.model_dump_json()).encode()).hexdigest()


def durable_write(path: Path, content: bytes) -> None:
    temporary = path.with_name(f"{path.name}.{uuid4().hex}.tmp")
    with temporary.open("xb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    os.replace(temporary, path)
    descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def durable_mkdir(path: Path) -> None:
    missing = []
    current = path
    while not current.exists():
        missing.append(current)
        current = current.parent
    path.mkdir(parents=True, exist_ok=True)
    for directory in reversed(missing):
        descriptor = os.open(directory.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


class GenerationStore:
    def __init__(self, root: str, config: GenerationConfig):
        self.root = Path(root).absolute()
        self.config = config
        self._loaded: GenerationSnapshot | None = None

    def tenant_path(self, tenant_id: str) -> Path:
        if not is_tenant_id(tenant_id):
            raise GenerationError("GENERATION_INVALID", "Invalid tenant ID")
        return self.root / self.config.deployment_id / tenant_id

    @contextmanager
    def index_lock(self):
        durable_mkdir(self.root)
        descriptor = os.open(self.root / ".index.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise GenerationError("INDEX_LOCKED", "Volume lock path must be a regular file")
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise GenerationError("INDEX_LOCKED", "Another index operation holds this volume lock") from None
            yield
        finally:
            os.close(descriptor)

    def load(self, tenant_id: str, generation_id: str | None = None) -> GenerationSnapshot | None:
        tenant = self.tenant_path(tenant_id)
        try:
            if generation_id is None:
                pointer = tenant / "active.json"
                if not pointer.exists():
                    return None
                generation_id = ActiveGeneration.model_validate_json(read_file(pointer, 1024)).generation_id
            else:
                ActiveGeneration(schema_version=1, generation_id=generation_id)
            if (self._loaded is not None and self._loaded.manifest.tenant_id == tenant_id
                    and self._loaded.manifest.generation_id == generation_id):
                return self._loaded
            directory = tenant / "generations" / generation_id
            manifest = GenerationManifest.model_validate_json(read_file(directory / "manifest.json", 128 * 1024))
            if manifest.tenant_id != tenant_id:
                raise ValueError("Generation tenant does not match")
            content = read_file(directory / "snapshot.json", 256 * 1024 * 1024)
            if hashlib.sha256(content).hexdigest() != manifest.snapshot_sha256 or manifest.generation_id != generation_id:
                raise ValueError("Snapshot hash/identity does not match")
            snapshot = GenerationSnapshot(manifest=manifest, prepared=PreparedImport.model_validate_json(content))
            self._loaded = snapshot
            return snapshot
        except (ValidationError, ValueError, OSError, SourceImportError):
            raise GenerationError("GENERATION_INVALID", "Stored generation is invalid; restore a complete snapshot") from None

    def require_active(self, tenant_id: str, *, index_host: str | None = None) -> GenerationSnapshot:
        snapshot = self.load(tenant_id)
        if snapshot is None:
            raise GenerationError("INDEX_EMPTY", "No published generation; run the indexing CLI")
        self.require_compatible(snapshot, index_host=index_host)
        return snapshot

    def require_compatible(self, snapshot: GenerationSnapshot, *, index_host: str | None = None) -> None:
        if snapshot.manifest.config != self.config or (index_host and snapshot.manifest.index_host != index_host):
            raise GenerationError("INDEX_INCOMPATIBLE", "Generation configuration differs; restore configuration or rebuild")

    def stage(self, manifest: GenerationManifest, prepared: PreparedImport) -> GenerationSnapshot:
        snapshot = GenerationSnapshot(manifest=manifest, prepared=prepared)
        directory = self.tenant_path(manifest.tenant_id) / "generations" / manifest.generation_id
        if directory.exists():
            raise GenerationError("GENERATION_INVALID", "Generation directory already exists")
        durable_mkdir(directory)
        durable_write(directory / "snapshot.json", prepared.model_dump_json().encode())
        durable_write(directory / "manifest.json", manifest.model_dump_json().encode())
        return snapshot

    def publish(self, snapshot: GenerationSnapshot) -> None:
        self.require_compatible(snapshot)
        self._loaded = None
        verified = self.load(snapshot.manifest.tenant_id, snapshot.manifest.generation_id)
        if verified != snapshot:
            raise GenerationError("GENERATION_INVALID", "Staged snapshot changed before publication")
        pointer = ActiveGeneration(schema_version=1, generation_id=snapshot.manifest.generation_id)
        durable_write(self.tenant_path(snapshot.manifest.tenant_id) / "active.json", pointer.model_dump_json().encode())

    def status(self, tenant_id: str, *, index_host: str | None = None) -> StatusResponse:
        try:
            snapshot = self.load(tenant_id)
        except GenerationError:
            return StatusResponse(tenant_id=tenant_id, status="ERROR", generation_id=None, compatible=False,
                                  documents_count=None, chunks_count=None, indexed_at=None)
        if snapshot is None:
            return StatusResponse(tenant_id=tenant_id, status="EMPTY", generation_id=None, compatible=False,
                                  documents_count=0, chunks_count=0, indexed_at=None)
        manifest = snapshot.manifest
        compatible = manifest.config == self.config and (index_host is None or manifest.index_host == index_host)
        return StatusResponse(tenant_id=tenant_id, status="READY" if compatible else "ERROR",
                              generation_id=manifest.generation_id, compatible=compatible,
                              documents_count=manifest.documents_count, chunks_count=manifest.chunks_count,
                              indexed_at=manifest.indexed_at)
