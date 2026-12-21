from typing import Literal

from pydantic import Field, model_validator

from app.models.requests import ContractModel


class SourceImportError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class SourceSpec(ContractModel):
    kind: Literal["markdown", "text", "pdf", "url"]
    path: str | None = None
    url: str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)

    @model_validator(mode="after")
    def location(self):
        if self.kind == "url":
            if not self.url or self.path is not None:
                raise ValueError("URL sources require only url")
        elif not self.path or self.url is not None:
            raise ValueError("File sources require only path")
        return self


class SourceManifest(ContractModel):
    schema_version: Literal[1]
    sources: list[SourceSpec]


class SourcePassage(ContractModel):
    original_text: str = Field(min_length=1)
    section_path: str | None = None
    page: int | None = Field(default=None, gt=0)


class SourceDocument(ContractModel):
    source_id: str
    source_version: str
    content_hash: str
    kind: Literal["markdown", "text", "pdf", "url"]
    title: str
    address: str
    source_file: str | None
    url: str | None
    passages: list[SourcePassage]


class SourceChunk(ContractModel):
    chunk_id: str
    source_id: str
    source_version: str
    source_file: str | None
    source_address: str
    source_kind: Literal["markdown", "text", "pdf", "url"]
    title: str
    section_path: str | None
    page: int | None
    url: str | None
    chunk_index: int
    original_text: str
    embedding_text: str
    token_count: int


class PreparedImport(ContractModel):
    tenant_id: str
    sources: list[SourceDocument]
    chunks: list[SourceChunk]
    parser_version: str
    chunking_version: str
