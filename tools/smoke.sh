#!/usr/bin/env bash
# Query a running, indexed stack through the Node API. Usage: NODE_BASE=<url> TENANT=<id> bash tools/smoke.sh
set -euo pipefail
die() { echo "$*" >&2; exit 1; }
for dependency in curl jq; do
  command -v "$dependency" >/dev/null 2>&1 || die "Required command missing: $dependency"
done
NODE_BASE="${NODE_BASE:-http://127.0.0.1:3000}"
TENANT="${TENANT:-demo}"
[[ "$TENANT" =~ ^[a-zA-Z0-9_-]{1,64}$ ]] || die 'Invalid TENANT'
curl -fsS --max-time 3 "$NODE_BASE/health" | jq -e '.status == "healthy"' >/dev/null
curl -fsS --max-time 3 "$NODE_BASE/ready" | jq -e '.status == "ready"' >/dev/null
payload="$(jq -cn --arg tenant "$TENANT" '{text:"Jaké jsou podmínky?",tenantId:$tenant,sessionId:"smoke"}')"
curl -fsS --max-time 30 -X POST "$NODE_BASE/v1/chat" -H 'Content-Type: application/json' -d "$payload" \
  | jq -e '(.text | length > 0) and (.generationId | length > 0) and (.responseSource != "mock")' >/dev/null
echo 'SMOKE OK'
