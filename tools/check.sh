#!/usr/bin/env bash
# Offline checks: no provider calls. Needs node, npm and uv, and tiktoken encodings in TIKTOKEN_CACHE_DIR.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

(cd widget && npm run check && npm run build)
(cd api && npm run lint:types && npm run build && npm run lint && npm test)
(
  cd python-rag
  uv sync --locked
  .venv/bin/ruff check .
  .venv/bin/python -B -m pytest -q
  .venv/bin/rag-eval validate
)
