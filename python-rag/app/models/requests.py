from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class HistoryMessage(ContractModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=10000)

    @field_validator("content")
    @classmethod
    def content_nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("History content must not be empty")
        return value


class QuerySettings(ContractModel):
    top_k: int = Field(default=5, ge=1, le=40)
    fallback_behavior: Literal["admit_unknown", "handoff", "generic"] = "admit_unknown"
    cache_enabled: bool = True


class QueryRequest(ContractModel):
    tenant_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    query: str = Field(min_length=1, max_length=10000)
    session_id: str = Field(min_length=1, max_length=128)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=6)
    settings: QuerySettings | None = None

    @field_validator("tenant_id")
    @classmethod
    def tenant_slug(cls, value: str) -> str:
        from app.validators import is_tenant_id
        if not is_tenant_id(value):
            raise ValueError("Invalid tenant ID")
        return value

    @field_validator("query", "session_id")
    @classmethod
    def nonempty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Invalid empty or control-character input")
        return value

    @field_validator("session_id")
    @classmethod
    def session_controls(cls, value: str) -> str:
        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("Session ID contains control characters")
        return value


class IndexRequest(ContractModel):
    tenant_id: str
    documents: list[dict] | None = None
