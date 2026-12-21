# API

Express server in TypeScript. It serves the built widget and demo page, validates and rate-limits public chat requests, and forwards them to the RAG service. It has no database; tenants are JSON files in `data/tenants/`.

Settings are in `settings.example`: `RAG_SERVICE_URL` with a matching `RAG_SERVICE_TOKEN`, an optional `ADMIN_TOKEN` (different from the service token), `QUOTA_DIR` and `DAILY_ATTEMPTS`. Without a RAG service the API starts, but `/ready` and chat return 503.

```sh
npm ci
npm run dev           # watch mode
npm run lint:types && npm run lint && npm test
npm run build
```

Routes are described in the [HTTP contract](../docs/api-contract.md).
