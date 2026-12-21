# HTTP contract

## Node API (public)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/v1/chat` | Ask a question |
| GET | `/v1/sources/:tenantId` | List published sources |
| GET | `/v1/sources/:tenantId/:sourceId` | Original passages of one source (`generationId` and `sourceVersion` query parameters required, `chunkId` optional) |
| GET | `/health` | Liveness |
| GET | `/ready` | Readiness: config, quota storage and a compatible active generation per tenant |
| GET | `/admin/index/:tenantId/status` | Index status (Bearer `ADMIN_TOKEN`) |
| POST | `/admin/cache/:tenantId/invalidate` | Clear the response cache (Bearer `ADMIN_TOKEN`; rejected with 403 in public mode) |

Static: `/demo/`, `/embed/`, `/widget.js`.

## RAG service (internal)

All `/rag/*` routes require `Authorization: Bearer <RAG_SERVICE_TOKEN>`.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/rag/query` | Retrieve, answer, cite |
| GET | `/rag/status/{tenant_id}` | Active generation and compatibility |
| POST | `/rag/cache/{tenant_id}/invalidate` | Clear the response cache |
| GET | `/rag/sources/{tenant_id}[/{source_id}]` | Published sources |
| GET | `/rag/ready` | Local readiness |
| GET | `/health` | Liveness |

## Chat request and response

```json
POST /v1/chat
{
  "text": "Do you offer returns?",
  "tenantId": "demo",
  "sessionId": "b1c2d3",
  "history": [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]
}
```

`text` is 1-10000 characters (and within the tenant limit), `sessionId` 1-128 characters, `history` at most six messages. Unknown fields are rejected.

```json
{
  "text": "Vrácení je možné do 14 dnů.",
  "type": "text",
  "citations": [{
    "sourceFile": "returns.md", "sourceId": "...", "sourceVersion": "...", "chunkId": "...",
    "title": "Vrácení", "snippet": "Vrácení je možné do 14 dnů.", "sectionPath": "Vrácení", "page": null, "url": null
  }],
  "generationId": "5f0c...",
  "insufficientEvidence": false,
  "responseSource": "rag"
}
```

When the documents do not answer the question, `insufficientEvidence` is `true` and `citations` is empty. Citation ids are checked against the retrieved passages, and `snippet` is always the original text.

## Errors

```json
{"error": {"code": "RATE_LIMIT_EXCEEDED", "message": "...", "requestId": "..."}}
```

| Status | Codes |
| --- | --- |
| 400 | `VALIDATION_ERROR` |
| 401 | `UNAUTHORIZED` |
| 403 | `TENANT_DISABLED`, `ORIGIN_NOT_ALLOWED`, `FORBIDDEN` |
| 404 | `TENANT_NOT_FOUND`, `NOT_FOUND` (also stale citations) |
| 413 | `PAYLOAD_TOO_LARGE` (body over 64 KiB) |
| 429 | `RATE_LIMIT_EXCEEDED` (with `Retry-After`) |
| 502 / 504 | `LLM_API_ERROR`, `UPSTREAM_TIMEOUT` |
| 503 | `SERVICE_UNAVAILABLE`, `LLM_NOT_CONFIGURED` |

Provider calls are not retried. The RAG service times out after 20 s and the Node API after 25 s.
