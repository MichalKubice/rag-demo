from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        extra="ignore",
    )

    # Blank configuration supports liveness; readiness and queries return 503.
    openai_api_key: str = ""
    pinecone_api_key: str = ""
    index_name: str = ""

    rag_service_token: str = ""
    inference_enabled: bool = True
    query_capacity: int = Field(default=5, ge=1, le=5)
    body_timeout_s: float = Field(default=10, gt=0, le=10)
    public_mode: bool = True
    query_timeout_s: float = Field(default=20, gt=0, le=20)
    provider_timeout_s: float = Field(default=8, gt=0, le=10)
    pinecone_host: str | None = None
    deployment_id: str = Field(default="rag-demo", pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    state_root: str = "../var/rag"
    embedding_dimensions: int = Field(default=1536, ge=1, le=3072)
    index_metric: str = Field(default="cosine", pattern=r"^(cosine|dotproduct|euclidean)$")
    freshness_timeout_s: float = Field(default=60, gt=0, le=300)
    freshness_poll_s: float = Field(default=0.5, gt=0, le=5)
    retrieval_mode: Literal["dense", "dense_rerank", "hybrid_rerank"] = "dense"
    dense_candidates: int = Field(default=20, ge=1, le=40)
    lexical_candidates: int = Field(default=20, ge=1, le=40)
    rerank_candidates: int = Field(default=40, ge=1, le=40)
    context_chunks: int = Field(default=5, ge=1, le=40)
    context_tokens: int = Field(default=3000, ge=1, le=16000)
    input_tokens: int = Field(default=6000, ge=1, le=32000)
    dense_min_score: float | None = Field(default=None, allow_inf_nan=False)
    rerank_min_score: float | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    rerank_model: Literal["bge-reranker-v2-m3"] = "bge-reranker-v2-m3"
    lexical_cache_entries: int = Field(default=4, ge=1, le=16)
    lexical_cache_tokens: int = Field(default=200000, ge=1, le=1000000)
    lexical_cache_chars: int = Field(default=2000000, ge=1, le=10000000)
    cache_entries: int = Field(default=128, ge=1, le=1000)
    cache_ttl_s: int = Field(default=300, ge=1, le=3600)
    rewrite_enabled: bool = False
    rewrite_output_tokens: int = Field(default=128, ge=1, le=256)
    answer_output_tokens: int = Field(default=512, ge=1, le=512)

    @model_validator(mode="after")
    def deadlines(self):
        if self.provider_timeout_s >= self.query_timeout_s:
            raise ValueError("Provider timeout must be shorter than query timeout")
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("Chunk overlap must be shorter than chunk token budget")
        return self

    openai_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"
    tenant_data_dir: str = "../api/data/tenants"
    source_root: str = "../examples"
    max_sources: int = Field(default=100, ge=1, le=100)
    max_chunks: int = Field(default=10000, ge=1, le=10000)
    max_file_bytes: int = Field(default=20 * 1024 * 1024, ge=1, le=20 * 1024 * 1024)
    max_pdf_pages: int = Field(default=100, ge=1, le=100)
    max_html_bytes: int = Field(default=2 * 1024 * 1024, ge=1, le=2 * 1024 * 1024)
    max_extracted_chars: int = Field(default=2_000_000, ge=1, le=2_000_000)
    pdf_timeout_s: float = Field(default=10, gt=0, le=60)
    pdf_memory_mb: int = Field(default=256, ge=64, le=1024)
    url_timeout_s: float = Field(default=10, gt=0, le=60)
    chunk_size: int = Field(default=500, ge=32, le=4096)
    chunk_overlap: int = Field(default=50, ge=0, le=1024)
    port: int = 8000
    log_level: str = "info"


settings = Settings()
