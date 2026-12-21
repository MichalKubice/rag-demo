import hashlib
import json
import logging
import time
from collections import OrderedDict

from fastapi import HTTPException
from langchain_core.documents import Document
from pydantic import ValidationError

from app.config import settings
from app.dependencies import current_retrieval_config, init_reranker
from app.models.answers import StructuredAnswer
from app.models.requests import QueryRequest, QuerySettings
from app.models.responses import QueryResponse, StatusResponse
from app.models.retrieval import RetrievalConfig
from app.services.generation import (
    build_prompt,
    make_fallback_response,
    model_encoding,
    prompt_version,
    rewrite_query,
    validate_history,
)
from app.services.generation_store import GenerationStore, current_generation_config
from app.services.lexical import LexicalCache
from app.services.retrieval import build_rag_chain, chunks_to_citations, prompt_tokens
from app.validators import load_enabled_tenant

logger = logging.getLogger(__name__)


class QueryCache:
    def __init__(self, ttl_s: int = 300, max_entries: int = 128):
        self._store = OrderedDict()
        self._max_entries = max_entries
        self._ttl = ttl_s

    def get(self, tenant_id: str, generation_id: str, query: str, *, version: str = "") -> QueryResponse | None:
        key = (tenant_id, generation_id, hashlib.sha256(query.encode()).hexdigest(), version)
        hit = self._store.get(key)
        if hit is None:
            return None
        resp, ts = hit
        if time.monotonic() - ts < self._ttl:
            self._store.move_to_end(key)
            return resp.model_copy(deep=True)
        del self._store[key]
        return None

    def set(self, tenant_id: str, generation_id: str, query: str, resp: QueryResponse, *, version: str = "") -> None:
        key = (tenant_id, generation_id, hashlib.sha256(query.encode()).hexdigest(), version)
        now = time.monotonic()
        for expired in [key for key, (_, ts) in self._store.items() if now - ts >= self._ttl]:
            del self._store[expired]
        self._store[key] = (resp.model_copy(deep=True), now)
        self._store.move_to_end(key)
        while len(self._store) > self._max_entries:
            self._store.popitem(last=False)

    def invalidate(self, tenant_id: str) -> None:
        for k in [k for k in self._store if k[0] == tenant_id]:
            del self._store[k]


class RagService:
    def __init__(
        self,
        index,
        embeddings,
        llm,
        data_dir: str,
        chunk_size: int,
        chunk_overlap: int,
        store: GenerationStore | None = None,
        retrieval_config: RetrievalConfig | None = None,
        reranker=None,
        retrieval_observer=None,
    ):
        self._data_dir = data_dir
        self._index = index
        self._embeddings = embeddings
        self._llm = llm
        self._prompt = build_prompt()
        self.store = store or GenerationStore(settings.state_root, current_generation_config(chunk_size, chunk_overlap))
        self._cache = QueryCache(settings.cache_ttl_s, settings.cache_entries)
        self.retrieval_config = retrieval_config or current_retrieval_config()
        self._reranker = reranker if reranker is not None else init_reranker()
        def observe(diagnostics):
            usage = {key: diagnostics.get(key) for key in ("read_units", "rerank_units")}
            usage["embedding_tokens"] = None
            logger.info("retrieval usage", extra={"tenant_id": diagnostics.get("tenant_id"),
                        "mode": self.retrieval_config.mode, "usage": usage})
            if retrieval_observer:
                retrieval_observer(diagnostics)
        self._retrieval_observer = observe
        self._lexical_cache = LexicalCache(entries=self.retrieval_config.lexical_cache_entries,
                                            tokens=self.retrieval_config.lexical_cache_tokens,
                                            chars=self.retrieval_config.lexical_cache_chars)

    def _request_version(self, req, config):
        payload = {"history": [message.model_dump() for message in req.history],
                   "settings": (req.settings or QuerySettings()).model_dump(),
                   "retrieval": config.model_dump(), "prompt": prompt_version(),
                   "rewrite": settings.rewrite_enabled, "rewrite_output": settings.rewrite_output_tokens,
                   "answer_output": settings.answer_output_tokens}
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

    async def process_query(self, req: QueryRequest) -> QueryResponse:
        load_enabled_tenant(req.tenant_id, self._data_dir)
        snapshot = self.store.require_active(req.tenant_id, index_host=self._index.host)
        generation = snapshot.manifest
        s = req.settings or QuerySettings()
        config = self.retrieval_config.model_copy(update={"context_chunks": min(s.top_k, self.retrieval_config.context_chunks)})
        validate_history(req.history, config.generation_model)
        encoding = model_encoding(config.generation_model)
        reserve = settings.rewrite_output_tokens if settings.rewrite_enabled and req.history else 0
        if prompt_tokens(self._prompt, req.query, [], encoding, history=req.history,
                         rewrite_tokens=reserve) > config.input_tokens:
            raise HTTPException(status_code=400, detail={"code": "VALIDATION_ERROR", "message": "Input exceeds token budget"})
        version = self._request_version(req, config)
        if s.cache_enabled:
            cached = self._cache.get(req.tenant_id, generation.generation_id, req.query, version=version)
            if cached is not None:
                return cached

        retrieval_query, rewrite_tokens = req.query, 0
        if reserve:
            retrieval_query, diagnostics = await rewrite_query(
                req.query, req.history, llm=self._llm, model=config.generation_model,
                input_tokens=config.input_tokens, output_tokens=settings.rewrite_output_tokens)
            rewrite_tokens = diagnostics["calculated_rewrite_query_tokens"]
            if self._retrieval_observer:
                self._retrieval_observer(diagnostics)
        chain = build_rag_chain(
            generation.namespace, embeddings=self._embeddings, llm=self._llm, index=self._index,
            top_k=s.top_k, prompt=self._prompt,
            chunks={chunk.chunk_id: chunk for chunk in snapshot.prepared.chunks},
            snapshot=snapshot, config=config, lexical_cache=self._lexical_cache,
            reranker=self._reranker, observer=self._retrieval_observer,
            output_tokens=settings.answer_output_tokens,
        )
        result = await chain.ainvoke({"question": req.query, "retrieval_query": retrieval_query,
                                     "history": req.history, "rewrite_tokens": rewrite_tokens})
        envelope = result.get("answer")
        raw = envelope.get("raw") if isinstance(envelope, dict) else None
        actual = getattr(raw, "usage_metadata", None)
        usage = {key: value for key, value in (actual or {}).items()
                 if key in ("input_tokens", "output_tokens", "total_tokens") and isinstance(value, int) and value >= 0}
        logger.info("answer usage", extra={"tenant_id": req.tenant_id, "mode": config.mode,
                    "usage": {"llm_tokens": usage or None, "embedding_tokens": None}})
        resp = self._evidence_response(result, snapshot, s.fallback_behavior, encoding)
        if s.cache_enabled:
            self._cache.set(req.tenant_id, generation.generation_id, req.query, resp, version=version)
        return resp

    def _evidence_response(self, result, snapshot, behavior, encoding):
        resp = make_fallback_response(behavior).model_copy(update={"generation_id": snapshot.manifest.generation_id})
        envelope = result.get("answer")
        if isinstance(envelope, dict) and envelope.get("parsing_error") is None:
            try:
                answer = StructuredAnswer.model_validate(envelope.get("parsed"))
                ids = answer.evidence_ids
                selected = {document.id for document in result.get("documents", [])}
                chunks = {chunk.chunk_id: chunk for chunk in snapshot.prepared.chunks}
                sources = {(source.source_id, source.source_version) for source in snapshot.prepared.sources}
                valid = (not answer.insufficient_evidence and bool(answer.text.strip()) and bool(ids)
                         and len(ids) == len(set(ids)) and all(chunk_id in selected and chunk_id in chunks for chunk_id in ids)
                         and len(encoding.encode(answer.text, disallowed_special=())) <= settings.answer_output_tokens)
                if valid and all((chunks[chunk_id].source_id, chunks[chunk_id].source_version) in sources for chunk_id in ids):
                    documents = [Document(id=chunk_id, page_content=chunks[chunk_id].original_text,
                                          metadata=chunks[chunk_id].model_dump()) for chunk_id in ids]
                    resp = QueryResponse(text=answer.text, type="text", citations=chunks_to_citations(documents),
                                         generation_id=snapshot.manifest.generation_id, insufficient_evidence=False,
                                         response_source="rag")
            except (ValidationError, TypeError, ValueError):
                pass
        return resp

    async def get_index_status(self, tenant_id: str) -> StatusResponse:
        load_enabled_tenant(tenant_id, self._data_dir)
        return self.store.status(tenant_id, index_host=self._index.host)

    def capture_source_snapshot(self, tenant_id: str):
        load_enabled_tenant(tenant_id, self._data_dir)
        return self.store.require_active(tenant_id, index_host=self._index.host)

    async def invalidate_cache(self, tenant_id: str) -> None:
        load_enabled_tenant(tenant_id, self._data_dir)
        self._cache.invalidate(tenant_id)
