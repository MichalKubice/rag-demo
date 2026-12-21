import math
import time
from pathlib import PurePosixPath

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.models.answers import StructuredAnswer
from app.models.generations import GenerationSnapshot
from app.models.responses import CitationModel
from app.models.retrieval import RetrievalConfig, RetrievalError
from app.models.sources import SourceChunk
from app.services.generation import generation_prompt, message_tokens, model_encoding, schema_tokens, structured_model
from app.services.lexical import LexicalCache
from app.services.reranking import reciprocal_rank_fusion


def format_docs(docs) -> str:
    return "\n\n".join(d.page_content for d in docs)


def prompt_tokens(prompt: ChatPromptTemplate, question: str, docs: list[Document], encoding,
                  *, history=(), rewrite_tokens: int = 0) -> int:
    return (message_tokens(generation_prompt(prompt, question, docs, history), encoding)
            + schema_tokens(StructuredAnswer, encoding) + rewrite_tokens)


def select_context(documents: list[Document], question: str, *, config: RetrievalConfig,
                   prompt: ChatPromptTemplate, history=(), rewrite_tokens: int = 0) -> tuple[list[Document], int, int]:
    encoding = model_encoding(config.generation_model)
    if prompt_tokens(prompt, question, [], encoding, history=history, rewrite_tokens=rewrite_tokens) > config.input_tokens:
        raise RetrievalError("Question and instructions exceed the configured input token budget")
    selected = []
    for document in documents:
        candidate = selected + [document]
        context_size = len(encoding.encode(format_docs(candidate), disallowed_special=()))
        size = prompt_tokens(prompt, question, candidate, encoding, history=history, rewrite_tokens=rewrite_tokens)
        if context_size <= config.context_tokens and size <= config.input_tokens:
            selected = candidate
        if len(selected) == config.context_chunks:
            break
    return (selected, len(encoding.encode(format_docs(selected), disallowed_special=())),
            prompt_tokens(prompt, question, selected, encoding, history=history, rewrite_tokens=rewrite_tokens))


async def dense_candidates(question: str, *, namespace: str, chunks: dict[str, SourceChunk] | None,
                           embeddings, index, limit: int, min_score: float | None = None) -> tuple[list[Document], int | None]:
    vector = await embeddings.aembed_query(question)
    result = await index.query(vector=vector, top_k=limit, include_metadata=True, namespace=namespace)
    if (not isinstance(result, dict) or not isinstance(result.get("matches"), list)
            or result.get("namespace", namespace) != namespace):
        raise RetrievalError("Dense retrieval returned an invalid response")
    documents, seen = [], set()
    for match in result["matches"]:
        if not isinstance(match, dict) or not isinstance(match.get("id"), str):
            raise RetrievalError("Dense retrieval returned an invalid candidate")
        chunk_id = match["id"]
        if chunk_id in seen or (chunks is not None and chunk_id not in chunks):
            continue
        score = match.get("score")
        if score is not None and (type(score) not in (int, float) or not math.isfinite(score)):
            raise RetrievalError("Dense retrieval returned an invalid score")
        if min_score is not None and (score is None or score < min_score):
            continue
        metadata = dict(match.get("metadata") or {})
        text = metadata.get("text")
        if chunks is not None:
            chunk = chunks[chunk_id]
            text = chunk.original_text
            metadata = {**metadata, **chunk.model_dump(exclude={"embedding_text", "original_text"}), "snippet": text}
        if isinstance(text, str) and text:
            documents.append(Document(id=chunk_id, page_content=text, metadata=metadata))
            seen.add(chunk_id)
        if len(documents) == limit:
            break
    usage = result.get("usage")
    read_units = usage.get("readUnits") if isinstance(usage, dict) else None
    if read_units is not None and (type(read_units) is not int or read_units < 0):
        raise RetrievalError("Dense retrieval returned invalid usage")
    return documents, read_units


async def retrieve_candidates(question: str, snapshot: GenerationSnapshot, *, embeddings, index,
                              config: RetrievalConfig, prompt: ChatPromptTemplate, lexical_cache: LexicalCache,
                              reranker=None, observer=None, answer_question: str | None = None,
                              history=(), rewrite_tokens: int = 0) -> dict:
    started = time.perf_counter()
    chunks = {chunk.chunk_id: chunk for chunk in snapshot.prepared.chunks}
    diagnostics = {"mode": config.mode, "retrieval_version": config.version,
                   "tenant_id": snapshot.manifest.tenant_id, "generation_id": snapshot.manifest.generation_id,
                   "snapshot_sha256": snapshot.manifest.snapshot_sha256,
                   "dense_chunk_ids": [], "lexical_chunk_ids": [], "retrieved_chunk_ids": [], "selected_chunk_ids": [],
                   "read_units": None, "rerank_units": 0 if config.mode == "dense" else None,
                   "calculated_embedding_input_tokens": len(model_encoding(snapshot.manifest.config.embedding_model)
                                                              .encode(question, disallowed_special=()))}
    try:
        stage = time.perf_counter()
        dense, diagnostics["read_units"] = await dense_candidates(
            question, namespace=snapshot.manifest.namespace, chunks=chunks, embeddings=embeddings, index=index,
            limit=config.dense_candidates, min_score=config.dense_min_score if config.mode == "dense" else None)
        diagnostics["dense_ms"] = (time.perf_counter() - stage) * 1000
        diagnostics["dense_chunk_ids"] = [document.id for document in dense]
        ids = diagnostics["dense_chunk_ids"]
        if config.mode == "hybrid_rerank":
            stage = time.perf_counter()
            lexical = await lexical_cache.search(question, snapshot, limit=config.lexical_candidates)
            diagnostics["lexical_ms"] = (time.perf_counter() - stage) * 1000
            diagnostics["lexical_chunk_ids"] = lexical
            ids = reciprocal_rank_fusion([ids, lexical], limit=config.rerank_candidates, k=config.rrf_k)
        if config.mode != "dense":
            if reranker is None:
                raise RetrievalError("Configured retrieval mode requires a reranker")
            candidates = [chunks[chunk_id] for chunk_id in ids[:config.rerank_candidates]]
            stage = time.perf_counter()
            ranked, diagnostics["rerank_units"] = await reranker.rerank(question, candidates)
            diagnostics["rerank_ms"] = (time.perf_counter() - stage) * 1000
            diagnostics["rerank_scores"] = {candidates[position].chunk_id: score for position, score in ranked}
            ids = [candidates[position].chunk_id for position, score in ranked
                   if config.rerank_min_score is None or score >= config.rerank_min_score]
        diagnostics["retrieved_chunk_ids"] = list(ids)
        dense_documents = {document.id: document for document in dense}
        documents = [dense_documents[chunk_id] if chunk_id in dense_documents else
                     Document(id=chunk_id, page_content=chunks[chunk_id].original_text,
                              metadata={**chunks[chunk_id].model_dump(exclude={"embedding_text", "original_text"}),
                                        "snippet": chunks[chunk_id].original_text}) for chunk_id in ids]
        selected, context_size, input_size = select_context(documents, answer_question or question, config=config,
                                                           prompt=prompt, history=history, rewrite_tokens=rewrite_tokens)
        diagnostics.update({"selected_chunk_ids": [document.id for document in selected],
                            "calculated_context_tokens": context_size, "calculated_input_tokens": input_size})
        return {"documents": selected, "retrieval_diagnostics": diagnostics}
    finally:
        diagnostics["retrieval_ms"] = (time.perf_counter() - started) * 1000
        if observer is not None:
            observer(diagnostics)


def build_rag_chain(
    namespace: str,
    *,
    embeddings: OpenAIEmbeddings,
    llm: ChatOpenAI,
    index,
    top_k: int,
    prompt: ChatPromptTemplate,
    chunks: dict[str, SourceChunk] | None = None,
    snapshot: GenerationSnapshot | None = None,
    config: RetrievalConfig | None = None,
    lexical_cache: LexicalCache | None = None,
    reranker=None,
    observer=None,
    output_tokens: int = 512,
) -> Runnable:
    async def retrieve(inputs: dict) -> dict:
        if snapshot is not None:
            if namespace != snapshot.manifest.namespace:
                raise RetrievalError("Retrieval namespace differs from captured generation")
            active_config = config or RetrievalConfig()
            result = await retrieve_candidates(inputs.get("retrieval_query", inputs["question"]), snapshot,
                                              embeddings=embeddings, index=index,
                                              config=active_config, prompt=prompt,
                                              lexical_cache=lexical_cache or LexicalCache(), reranker=reranker, observer=observer,
                                              answer_question=inputs["question"], history=inputs.get("history", ()),
                                              rewrite_tokens=inputs.get("rewrite_tokens", 0))
        else:
            documents, _usage = await dense_candidates(inputs["question"], namespace=namespace, chunks=chunks,
                                                       embeddings=embeddings, index=index, limit=top_k)
            result = {"documents": documents}
        return {**inputs, **result}

    async def answer(inputs: dict) -> dict:
        envelope = None
        if inputs["documents"]:
            value = generation_prompt(prompt, inputs["question"], inputs["documents"], inputs.get("history", ()))
            envelope = await structured_model(llm, StructuredAnswer, output_tokens=output_tokens).ainvoke(value)
        return {**inputs, "answer": envelope}

    return RunnableLambda(retrieve) | RunnableLambda(answer)


def chunks_to_citations(documents) -> list[CitationModel]:
    out: list[CitationModel] = []
    for document in documents:
        metadata = document.metadata or {}
        source = metadata.get("source_file")
        source_file = PurePosixPath(source.replace("\\", "/")).name if isinstance(source, str) and source else None
        out.append(CitationModel(
            source_file=source_file, source_id=metadata.get("source_id"), source_version=metadata.get("source_version"),
            chunk_id=metadata.get("chunk_id"), title=metadata.get("title") or source_file or "",
            snippet=(metadata.get("snippet") or document.page_content)[:300],
            section_path=metadata.get("section_path") or None, page=metadata.get("page"), url=metadata.get("url"),
        ))
    return out
