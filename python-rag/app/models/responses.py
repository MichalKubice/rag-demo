from datetime import datetime
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator

from app.models.requests import ContractModel


def validate_https(value: str | None) -> str | None:
    if value is not None:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("URL must be public HTTPS")
    return value


class CitationModel(ContractModel):
    source_file: str | None
    source_id: str | None = Field(min_length=1)
    source_version: str | None = Field(min_length=1)
    chunk_id: str | None = Field(min_length=1)
    title: str
    snippet: str = Field(min_length=1)
    section_path: str | None = Field(min_length=1)
    page: int | None = Field(gt=0)
    url: str | None

    @field_validator("source_file")
    @classmethod
    def basename(cls, value: str | None) -> str | None:
        if value is not None and (not value or PurePosixPath(value).name != value or "\\" in value
                                  or any(ord(char) < 32 or ord(char) == 127 for char in value)):
            raise ValueError("source_file must be a basename")
        return value

    _https = field_validator("url")(validate_https)


class QueryResponse(ContractModel):
    text: str = Field(min_length=1)
    type: Literal["text", "link", "error"]
    link_url: str | None = None
    citations: list[CitationModel]
    generation_id: str | None = Field(min_length=1)
    insufficient_evidence: bool
    response_source: Literal["rag", "fallback", "mock"]

    _https = field_validator("link_url")(validate_https)

    @model_validator(mode="after")
    def semantics(self):
        if self.type == "link" and self.link_url is None:
            raise ValueError("Link response requires link_url")
        if self.response_source == "fallback" and (self.citations or not self.insufficient_evidence):
            raise ValueError("Fallback must admit missing evidence and contain no citations")
        return self


class StatusResponse(ContractModel):
    tenant_id: str
    status: Literal["READY", "UPDATING", "ERROR", "EMPTY"]
    generation_id: str | None
    compatible: bool
    documents_count: int | None = Field(ge=0)
    chunks_count: int | None = Field(ge=0)
    indexed_at: str | None

    @field_validator("indexed_at")
    @classmethod
    def utc_date(cls, value: str | None) -> str | None:
        if value is not None:
            date = datetime.fromisoformat(value)
            if date.utcoffset() is None or date.utcoffset().total_seconds() != 0:
                raise ValueError("indexed_at must be UTC")
        return value

    @model_validator(mode="after")
    def ready_generation(self):
        if self.status == "READY" and (not self.compatible or self.generation_id is None):
            raise ValueError("READY requires a compatible generation")
        return self


class HealthResponse(ContractModel):
    status: str
    timestamp: str
    version: str


class CacheInvalidateResponse(ContractModel):
    tenant_id: str
    message: Literal["Cache invalidated"]
