import math
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.models.requests import ContractModel
from app.models.sources import PreparedImport


class GenerationError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class GenerationConfig(ContractModel):
    deployment_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    embedding_model: str
    embedding_dimensions: int = Field(gt=0)
    index_name: str
    metric: Literal["cosine", "dotproduct", "euclidean"]
    python_runtime: str
    parser_version: str
    chunking_version: str


class GenerationManifest(ContractModel):
    schema_version: Literal[1]
    tenant_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    generation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    namespace: str
    config: GenerationConfig
    index_host: str
    input_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    snapshot_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    documents_count: int = Field(gt=0, le=100)
    chunks_count: int = Field(gt=0, le=10000)
    indexed_at: str
    last_write_lsn: int = Field(ge=0)
    probe_vector: list[float] = Field(min_length=1)

    @field_validator("indexed_at")
    @classmethod
    def utc_date(cls, value: str) -> str:
        date = datetime.fromisoformat(value)
        if date.utcoffset() is None or date.utcoffset().total_seconds() != 0:
            raise ValueError("indexed_at must be UTC")
        return value

    @model_validator(mode="after")
    def identity(self):
        expected = f"{self.config.deployment_id}:{self.tenant_id}:{self.generation_id}"
        if (self.namespace != expected or len(self.probe_vector) != self.config.embedding_dimensions
                or any(not math.isfinite(value) for value in self.probe_vector)):
            raise ValueError("Invalid generation namespace or vector dimensions")
        return self


class ActiveGeneration(ContractModel):
    schema_version: Literal[1]
    generation_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class GenerationSnapshot(ContractModel):
    manifest: GenerationManifest
    prepared: PreparedImport

    @model_validator(mode="after")
    def complete(self):
        manifest, prepared = self.manifest, self.prepared
        if (manifest.tenant_id != prepared.tenant_id or manifest.documents_count != len(prepared.sources)
                or manifest.chunks_count != len(prepared.chunks)
                or manifest.config.parser_version != prepared.parser_version
                or manifest.config.chunking_version != prepared.chunking_version
                or len({chunk.chunk_id for chunk in prepared.chunks}) != len(prepared.chunks)):
            raise ValueError("Generation snapshot is incomplete")
        return self
