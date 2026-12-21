# Sources

Each tenant has `SOURCE_ROOT/<tenant_id>/sources.json`:

```json
{"schema_version": 1, "sources": [
  {"kind": "markdown", "path": "obchod.md"},
  {"kind": "text", "path": "kontakt.txt"},
  {"kind": "pdf", "path": "zaruka.pdf", "title": "Záruka a servis"},
  {"kind": "url", "url": "https://example.com/article"}
]}
```

Files are read only inside the tenant directory. Unknown fields, duplicates and empty manifests are rejected, and nothing is crawled.

## Chunking

Markdown is split by heading, then by tokens with the embedding model's tokenizer; paragraphs, lists and tables stay together when they fit. `CHUNK_SIZE` (500) counts the whole embedding input, including the title and section prefix; `CHUNK_OVERLAP` (50) is a maximum. The original passage is stored and cited; the prefixed text is used only for embedding.

## URL import

Only HTTPS on port 443 without credentials. Every DNS answer must be a public address, the connection goes to the checked address, and each redirect is validated again. Proxy variables are ignored. Responses are decompressed incrementally with a size cap and extracted with trafilatura.
