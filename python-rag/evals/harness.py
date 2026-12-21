import asyncio
import platform
import time
from datetime import datetime, timezone

from app.models.requests import QueryRequest, QuerySettings
from evals.mapping import validate_mapping
from evals.metrics import latency_metrics, refusal_metrics, retrieval_metrics
from evals.models import Dataset, EvaluationError, FrozenCorpus, Mapping


async def run_evaluation(dataset: Dataset, corpus: FrozenCorpus, mapping: Mapping, runner, *, backend: str,
                         split: str, k: int, versions: dict) -> dict:
    validate_mapping(dataset, corpus, mapping)
    if backend == "stub" and split != "development":
        raise EvaluationError("Stub harness checks may use development only")
    rows = []
    for case in dataset.cases:
        if case.split != split:
            continue
        started = time.perf_counter()
        try:
            result = await runner(case)
        except Exception as error:
            result = {"response": None, "retrieved_chunk_ids": [], "provider_usage": None,
                      "error": type(error).__name__}
        rows.append({"case_id": case.case_id, "tenant_id": case.tenant_id, "answerable": case.answerable,
                     "relevant_chunk_ids": mapping.relevant_chunks[case.case_id],
                     "latency_ms": (time.perf_counter() - started) * 1000,
                     "manual_correct": None, "manual_fully_grounded": None, "manual_citations_correct": None,
                     "manual_refusal_correct": None, **result})
    errors = sum(row.get("error") is not None for row in rows)
    return {"schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
            "backend": backend, "purpose": "harness-only" if backend == "stub" else "quality-evaluation",
            "mode": versions.get("retrieval_config", {}).get("mode", "dense"),
            "split": split, "dataset_version": dataset.dataset_version,
            "dataset_sha256": mapping.dataset_sha256, "corpus_version": dataset.corpus_version,
            "frozen_corpus_sha256": mapping.corpus_sha256, "python_runtime": platform.python_version(),
            "versions": versions, "rows": rows, "retrieval": retrieval_metrics(rows, k=k),
            "refusal": refusal_metrics(rows), "latency": latency_metrics(rows),
            "errors": errors,
            "provider_calls": versions.get("control_plane_calls", 0) + sum(row.get("provider_calls", 0) for row in rows)}


def stub_runner(corpus: FrozenCorpus, k: int):
    async def run(case):
        chunks = corpus.snapshots[case.tenant_id].chunks[:k]
        return {"retrieved_chunk_ids": [chunk.chunk_id for chunk in chunks], "response": {
            "text": "OFFLINE STUB: harness check, not a RAG answer.",
            "citations": [], "insufficient_evidence": False, "response_source": "mock"},
            "provider_usage": {"llm_tokens": None, "embedding_tokens": None, "read_units": None, "rerank_units": None},
            "provider_calls": 0, "error": None}
    return run


class PinnedStore:
    def __init__(self, store, snapshots):
        self.store, self.snapshots = store, snapshots

    def require_active(self, tenant_id, *, index_host=None):
        snapshot = self.snapshots[tenant_id]
        if snapshot.manifest.tenant_id != tenant_id:
            raise EvaluationError("Captured snapshot belongs to another tenant")
        self.store.require_compatible(snapshot, index_host=index_host)
        return snapshot


class MeteredIndex:
    def __init__(self, index, spend):
        self.index, self.spend = index, spend
        self.host = index.host
        self.ids, self.read_units = [], None

    async def query(self, **kwargs):
        self.spend()
        result = await self.index.query(**kwargs)
        self.ids = [match["id"] for match in result["matches"]]
        self.read_units = result.get("usage", {}).get("readUnits")
        return result


class MeteredProviders:
    def __init__(self, embeddings, llm, budget):
        self.embeddings, self.llm, self.budget = embeddings, llm, budget
        self.calls, self.tokens = 0, None
        self.usage_calls = []

    def spend(self):
        if self.calls >= self.budget:
            raise EvaluationError("Provider call budget exhausted")
        self.calls += 1

    async def aembed_query(self, question):
        self.spend()
        return await self.embeddings.aembed_query(question)

    def with_structured_output(self, schema, **kwargs):
        from langchain_core.runnables import RunnableLambda

        runnable = self.llm.with_structured_output(schema, **kwargs)

        async def generate(prompt):
            self.spend()
            result = await runnable.ainvoke(prompt)
            usage = getattr(result.get("raw"), "usage_metadata", None)
            self.usage_calls.append(usage)
            if all(isinstance(value, dict) for value in self.usage_calls):
                self.tokens = {key: sum(value.get(key, 0) for value in self.usage_calls)
                               for key in ("input_tokens", "output_tokens", "total_tokens")}
            else:
                self.tokens = None
            return result

        return RunnableLambda(generate)


class MeteredReranker:
    def __init__(self, reranker, spend):
        self.reranker, self.spend = reranker, spend

    async def rerank(self, question, chunks):
        if chunks:
            self.spend()
        return await self.reranker.rerank(question, chunks)


class LiveCaseRunner:
    def __init__(self, service, index, meter, *, k, timeout_s, diagnostics=None):
        self.service, self.index, self.meter = service, index, meter
        self.k, self.timeout_s = k, timeout_s
        self.diagnostics = diagnostics if diagnostics is not None else {}

    async def __call__(self, case):
        self.index.ids, self.index.read_units, self.meter.tokens = [], None, None
        self.meter.usage_calls = []
        self.diagnostics.clear()
        before = self.meter.calls
        response, error = None, None
        try:
            request = QueryRequest(tenant_id=case.tenant_id, query=case.query, session_id="public-evaluation",
                                   history=case.history, settings=QuerySettings(top_k=self.k, cache_enabled=False))
            async with asyncio.timeout(self.timeout_s):
                response = await self.service.process_query(request)
        except Exception as failure:
            error = type(failure).__name__
        return {"retrieved_chunk_ids": list(self.diagnostics.get("retrieved_chunk_ids", [])),
                "retrieval_diagnostics": dict(self.diagnostics), "response": response.model_dump() if response else None,
                "provider_calls": self.meter.calls - before,
                "provider_usage": {"llm_tokens": self.meter.tokens, "llm_usage_calls": list(self.meter.usage_calls),
                                   "embedding_tokens": None,
                                   "read_units": self.index.read_units,
                                   "rerank_units": self.diagnostics.get("rerank_units")}, "error": error}


async def live_runner(corpus: FrozenCorpus, *, k: int, namespaces: list[str], call_budget: int, mode: str = "dense"):
    from app.config import settings
    from app.dependencies import current_retrieval_config, init_embedding_model, init_llm, init_pinecone, init_reranker
    from app.services.generation import prompt_version
    from app.services.generation_store import GenerationStore, current_generation_config
    from app.services.rag_service import RagService

    config = current_retrieval_config(mode=mode, context_chunks=k)
    store = GenerationStore(settings.state_root, current_generation_config(settings.chunk_size, settings.chunk_overlap))
    snapshots = {tenant: store.require_active(tenant) for tenant in corpus.snapshots}
    if set(namespaces) != {snapshot.manifest.namespace for snapshot in snapshots.values()}:
        raise EvaluationError("Authorization must name exactly the captured generation namespaces")
    for tenant, snapshot in snapshots.items():
        if snapshot.prepared != corpus.snapshots[tenant]:
            raise EvaluationError("Active snapshot differs from frozen evaluation corpus; remap before running")
    if call_budget < 1:
        raise EvaluationError("Provider call budget must be positive")
    meter = MeteredProviders(init_embedding_model(), init_llm(), call_budget)
    # Resolving an unspecified host is itself a control-plane provider request.
    if not settings.pinecone_host:
        meter.spend()
    index = MeteredIndex(await init_pinecone(), meter.spend)
    control_plane_calls = meter.calls
    diagnostics = {}
    service = RagService(index, meter, meter, settings.tenant_data_dir,
                         settings.chunk_size, settings.chunk_overlap, store=PinnedStore(store, snapshots),
                         retrieval_config=config, reranker=MeteredReranker(init_reranker(), meter.spend),
                         retrieval_observer=diagnostics.update)
    versions = {"generation_model": settings.openai_model, "embedding_model": settings.embedding_model,
                "rewrite_enabled": settings.rewrite_enabled, "rewrite_output_tokens": settings.rewrite_output_tokens,
                "answer_output_tokens": settings.answer_output_tokens, "history_tokens": 2000,
                "embedding_dimensions": settings.embedding_dimensions,
                "prompt_sha256": prompt_version(),
                "retrieval_config": {**config.model_dump(), "top_k": k, "cache_enabled": False},
                "retrieval_version": config.version,
                "generations": {tenant: snapshot.manifest.model_dump() for tenant, snapshot in snapshots.items()},
                "namespaces": namespaces, "provider_call_budget": call_budget,
                "control_plane_calls": control_plane_calls}
    return LiveCaseRunner(service, index, meter, k=k, timeout_s=settings.query_timeout_s, diagnostics=diagnostics), versions
