# Index generations

Indexing is a CLI, not an HTTP endpoint. From `python-rag`:

```sh
uv run rag-index index --tenant demo
uv run rag-index status --tenant demo
uv run rag-index restore --tenant demo --generation <id>
uv run rag-index index --tenant demo --rebuild   # after vectors were lost in Pinecone
```

`make index` and `make status` run the same commands in the container. Only `index`, `restore` and queries call providers.

## How it works

Each run imports the sources, embeds the chunks and upserts them into a new Pinecone namespace named after the deployment, tenant and generation. The import is fingerprinted with the embedding model, dimensions, metric and chunking version; an unchanged fingerprint is a no-op.

Before publishing, every expected id must be fetched and returned by filtered queries, and the query LSN must reach the write LSN. Then the snapshot (sources, original passages, chunk ids) is written under `STATE_ROOT/<deployment>/<tenant>/generations/<id>/` and `active.json` is switched by atomic rename. If anything fails earlier, the old generation stays active. A file lock allows one indexing run at a time.

The server reads the pointer on each query and uses that one generation for retrieval and citations. If the manifest does not match the configured model or index, status reports `ERROR` and queries return 503. Old generations are kept.

Exit codes: 0 success, 2 invalid settings or tenant, 3 volume locked, 4 incompatible generation or freshness failure, 5 import, provider or storage failure, 130 interrupted.
