# RAG service

FastAPI service that indexes sources into Pinecone, retrieves passages, asks OpenAI for a structured answer and returns it with citations. Details: [retrieval](../docs/retrieval.md), [sources](../docs/sources.md), [generations](../docs/generations.md), [HTTP contract](../docs/api-contract.md).

## Run locally

Create a Pinecone serverless index (dimension 1536, metric cosine); the service does not create it. Set the variables from `settings.example` in your environment (`OPENAI_API_KEY`, `PINECONE_API_KEY`, `INDEX_NAME`, `PINECONE_HOST`, `RAG_SERVICE_TOKEN`), then:

```sh
uv sync --locked
uv run rag-index index --tenant demo
uv run python -m app.main
```

Swagger UI is at <http://localhost:8000/docs>. Without keys the service starts but readiness and queries return 503.

## Layout

- `app/routers`, `app/services` - HTTP routes, retrieval, generation, chunking, source import
- `app/cli.py` - `rag-index` (index, status, restore)
- `evals/` - Czech evaluation dataset, frozen corpus and the `rag-eval` CLI, see [evaluation](../docs/evaluation.md)
- `tests/` - offline tests with stubbed providers

```sh
uv run ruff check .
uv run pytest
```

The tests need the tiktoken encodings: `TIKTOKEN_CACHE_DIR=<dir> python ../tools/tokenizer-assets.py`, then export the same variable.
