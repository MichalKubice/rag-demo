import hashlib
from typing import Literal

from pydantic import ConfigDict, Field

from app.models.requests import ContractModel


class RetrievalError(ValueError):
    pass


class RetrievalConfig(ContractModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    mode: Literal["dense", "dense_rerank", "hybrid_rerank"] = "dense"
    dense_candidates: int = Field(default=20, ge=1, le=40)
    lexical_candidates: int = Field(default=20, ge=1, le=40)
    rerank_candidates: int = Field(default=40, ge=1, le=40)
    context_chunks: int = Field(default=5, ge=1, le=40)
    context_tokens: int = Field(default=3000, ge=1, le=16000)
    input_tokens: int = Field(default=6000, ge=1, le=32000)
    dense_min_score: float | None = Field(default=None, allow_inf_nan=False)
    rerank_min_score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    rerank_model: Literal["bge-reranker-v2-m3"] = "bge-reranker-v2-m3"
    generation_model: str = "gpt-4o-mini"
    rrf_k: int = Field(default=60, ge=1, le=1000)
    lexical_cache_entries: int = Field(default=4, ge=1, le=16)
    lexical_cache_tokens: int = Field(default=200000, ge=1, le=1000000)
    lexical_cache_chars: int = Field(default=2000000, ge=1, le=10000000)

    @property
    def version(self) -> str:
        return hashlib.sha256(("retrieval-v1:unicode-nfkd-code-v1:" + self.model_dump_json()).encode()).hexdigest()
