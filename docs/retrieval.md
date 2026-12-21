# Retrieval

`RETRIEVAL_MODE` selects the strategy on the server; the browser cannot change it.

| Mode | Steps |
| --- | --- |
| `dense` (default) | Embed the query, take the 20 nearest chunks from Pinecone |
| `dense_rerank` | Dense candidates, reranked with Pinecone `bge-reranker-v2-m3` |
| `hybrid_rerank` | Dense (20) and BM25 (20) candidates merged with reciprocal rank fusion (k=60), at most 40 reranked |

All modes search the same active generation. The reranker returns positions only, which are mapped back to the original local chunks.

Context selection takes up to 5 whole chunks in ranked order, within 3000 context tokens and 6000 input tokens. A chunk that does not fit is skipped, never cut. `DENSE_MIN_SCORE` and `RERANK_MIN_SCORE` are optional rejection thresholds, unset by default. Reranker errors are returned as errors, with no silent fallback to dense.

 Retrieval

`RETRIEVAL_MODE` selects the strategy on the server; the browser cannot change it.

| Mode | Steps |
| --- | --- |
| `dense` (default) | Embed the query, take the 20 nearest chunks from Pinecone |
| `dense_rerank` | Dense candidates, reranked with Pinecone `bge-reranker-v2-m3` |
| `hybrid_rerank` | Dense (20) and BM25 (20) candidates merged with reciprocal rank fusion (k=60), at most 40 reranked |

All modes search the same active generation. The reranker returns positions only, which are mapped back to the original local chunks.

Context selection takes up to 5 whole chunks in ranked order, within 3000 context tokens and 6000 input tokens. A chunk that does not fit is skipped, never cut. `DENSE_MIN_SCORE` and `RERANK_MIN_SCORE` are optional rejection thresholds, unset by default. Reranker errors are returned as errors, with no silent fallback to dense.