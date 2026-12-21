from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.models.requests import ContractModel
from app.models.responses import CitationModel, validate_https


class PublishedSource(ContractModel):
    source_id: str = Field(pattern=r"^source-[a-f0-9]{64}$")
    source_version: str = Field(pattern=r"^[a-f0-9]{64}$")
    kind: Literal["markdown", "text", "pdf", "url"]
    title: str = Field(min_length=1, max_length=300)
    source_file: str | None
    url: str | None

    _basename = field_validator("source_file")(CitationModel.basename.__func__)
    _https = field_validator("url")(validate_https)


class PublishedPassage(ContractModel):
    text: str = Field(min_length=1, max_length=2000000)
    section_path: str | None
    page: int | None = Field(gt=0)


class CitationPassage(PublishedPassage):
    chunk_id: str = Field(pattern=r"^chunk-[a-f0-9]{64}$")


class PublishedSourceList(ContractModel):
    tenant_id: Literal["demo", "atelier"]
    generation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    sources: list[PublishedSource] = Field(max_length=100)


class PublishedSourceDetail(ContractModel):
    tenant_id: Literal["demo", "atelier"]
    generation_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    source: PublishedSource
    passages: list[PublishedPassage] = Field(min_length=1, max_length=10000)
    citation_passage: CitationPassage | None

    @model_validator(mode="after")
    def text_budget(self):
        if sum(len(passage.text) for passage in self.passages) > 2000000:
            raise ValueError("Published source exceeds text budget")
        return self
