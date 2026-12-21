# Runbook

## Start

`make demo` builds both images and starts Node on `127.0.0.1:3000`; the RAG service is reachable only inside the Compose network. `settings.example` supplies defaults and exported shell variables override them. Without keys `/health` and the UI work while `/ready` and chat return 503. Startup never indexes.

After setting the keys, index each tenant (`make index TENANT=demo`, `make index TENANT=atelier`) and check with `make status` and `make smoke`. The Pinecone index must be serverless with dimension 1536 and metric cosine, unless the embedding settings are changed to match.

## Limits

- Daily limit: `DAILY_ATTEMPTS` (default 100, UTC day) chat attempts for the whole instance, cache hits included. Attempts are not refunded after errors or restarts. The counter lives in a file on the `quota` volume, written before the request is dispatched; one Node process owns it. A damaged counter blocks chat with 503, so inspect it instead of deleting it.
- Per-minute limits per session and per client IP.
- The RAG service runs at most 5 queries at once with no queue; extra requests get 503 with `Retry-After: 1`.
- `INFERENCE_ENABLED=false` stops new inference.

The client IP is the socket address. Behind a reverse proxy set `TRUSTED_PROXY_PEER` to the proxy's exact IP; only then is `X-Forwarded-For` used.

## State

Two volumes: `manifests` (index generations) and `quota`. Keep both when recreating containers. If `manifests` is lost, restore the files or re-run `rag-index index --rebuild`; see [generations](generations.md).
