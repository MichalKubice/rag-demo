# Czech RAG demo

Question answering over small Czech knowledge bases with citations to the original passages. The demo corpora and evaluation questions are Czech, so answers are in Czech.

```
widget (Svelte) -> Node API (Express) -> RAG service (FastAPI, LangChain) -> OpenAI / Pinecone
```

Retrieval modes (`RETRIEVAL_MODE`): `dense`, `dense_rerank`, `hybrid_rerank` (dense + BM25 + rerank). The evaluation set has 80 Czech questions.

## Quickstart

```sh
export OPENAI_API_KEY=... PINECONE_API_KEY=... INDEX_NAME=... PINECONE_HOST=... RAG_SERVICE_TOKEN=...
make demo                      # http://127.0.0.1:3000/demo/
make index TENANT=demo         # calls OpenAI and Pinecone
make index TENANT=atelier
```

Needs a serverless Pinecone index (dimension 1536, cosine). Settings: `settings.example`. Tests: `make check`.

## Embed

```html
<script src="https://YOUR-HOST/widget.js" data-tenant="demo" data-api="https://YOUR-HOST" defer></script>
```

## Status

Retrieval, citations, index generations and the HTTP contract are covered by offline tests with stubbed providers. Quality against live OpenAI and Pinecone has not been measured yet.

[HTTP contract](docs/api-contract.md) | [Retrieval](docs/retrieval.md) | [Sources](docs/sources.md) | [Generations](docs/generations.md) | [Evaluation](docs/evaluation.md) | [Runbook](docs/runbook.md)
