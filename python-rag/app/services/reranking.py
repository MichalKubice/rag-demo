import math

from app.models.retrieval import RetrievalError
from app.models.sources import SourceChunk
from app.services.pinecone_client import request_response


def reciprocal_rank_fusion(branches: list[list[str]], *, limit: int, k: int = 60) -> list[str]:
    scores: dict[str, float] = {}
    for branch in branches:
        for rank, chunk_id in enumerate(dict.fromkeys(branch), start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (k + rank)
    return sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))[:limit]


class PineconeReranker:
    def __init__(self, *, api_key: str, timeout_s: float, model: str = "bge-reranker-v2-m3"):
        self._api_key, self._timeout_s, self.model = api_key, timeout_s, model

    async def rerank(self, question: str, chunks: list[SourceChunk]) -> tuple[list[tuple[int, float]], int]:
        if not chunks:
            return [], 0
        response = await request_response("POST", "https://api.pinecone.io/rerank", api_key=self._api_key,
                                          timeout_s=self._timeout_s, payload={
                                              "model": self.model, "query": question,
                                              "documents": [{"id": chunk.chunk_id, "text": chunk.embedding_text}
                                                            for chunk in chunks],
                                              "rank_fields": ["text"], "return_documents": False, "top_n": len(chunks),
                                          })
        body = response.body
        if not isinstance(body, dict) or body.get("model") != self.model:
            raise RetrievalError("Reranker returned an unexpected model")
        data, usage = body.get("data"), body.get("usage")
        units = usage.get("rerank_units") if isinstance(usage, dict) else None
        if not isinstance(data, list) or len(data) != len(chunks) or type(units) is not int or units < 0:
            raise RetrievalError("Reranker returned invalid results or usage")
        ranked, indexes = [], set()
        for item in data:
            if not isinstance(item, dict):
                raise RetrievalError("Reranker returned an invalid result")
            position, score = item.get("index"), item.get("score")
            if (type(position) is not int or not 0 <= position < len(chunks) or position in indexes
                    or type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1):
                raise RetrievalError("Reranker returned invalid indexes or scores")
            indexes.add(position)
            ranked.append((position, float(score)))
        return sorted(ranked, key=lambda result: (-result[1], result[0])), units
