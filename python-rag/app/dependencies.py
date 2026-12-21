from typing import TYPE_CHECKING

from fastapi import HTTPException, Request
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.config import settings
from app.models.retrieval import RetrievalConfig
from app.services.pinecone_client import PineconeIndex, request_json
from app.services.reranking import PineconeReranker

if TYPE_CHECKING:
    from app.services.rag_service import RagService


async def init_pinecone() -> PineconeIndex:
    host = settings.pinecone_host
    if not host:
        response = await request_json(
            "GET", f"https://api.pinecone.io/indexes/{settings.index_name}",
            api_key=settings.pinecone_api_key, timeout_s=settings.provider_timeout_s,
        )
        host = response["host"]
    return PineconeIndex(host=host, api_key=settings.pinecone_api_key, timeout_s=settings.provider_timeout_s)


def init_embedding_model() -> OpenAIEmbeddings:
    return OpenAIEmbeddings(
        model=settings.embedding_model,
        api_key=settings.openai_api_key,
        timeout=settings.provider_timeout_s,
        max_retries=0,
        dimensions=settings.embedding_dimensions,
    )


def init_llm() -> ChatOpenAI:
    return ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        timeout=settings.provider_timeout_s,
        max_retries=0,
        temperature=0,
        max_tokens=settings.answer_output_tokens,
    )


def current_retrieval_config(*, mode: str | None = None, context_chunks: int | None = None) -> RetrievalConfig:
    fields = {name: getattr(settings, name) for name in RetrievalConfig.model_fields if hasattr(settings, name)}
    return RetrievalConfig(**{**fields, "mode": mode or settings.retrieval_mode,
                              "generation_model": settings.openai_model,
                              "context_chunks": context_chunks if context_chunks is not None else settings.context_chunks})


def init_reranker() -> PineconeReranker:
    return PineconeReranker(api_key=settings.pinecone_api_key, timeout_s=settings.provider_timeout_s,
                            model=settings.rerank_model)


def get_rag_service(request: Request) -> "RagService":
    service = getattr(request.app.state, "rag_service", None)
    if not settings.inference_enabled or service is None:
        raise HTTPException(status_code=503, detail={"code": "SERVICE_UNAVAILABLE", "message": "RAG is not configured"})
    return service
