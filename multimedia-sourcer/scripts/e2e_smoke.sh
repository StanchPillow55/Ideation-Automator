#!/usr/bin/env bash
# Upload two sources, run the pipeline, approve the evidence and fetch the brief.
set -euo pipefail
API="${API_BASE:-http://localhost:8000}"
cd "$(dirname "$0")/.."
get() { python3 -c 'import sys,json; d=json.load(sys.stdin); print(eval(sys.argv[1],{"d":d,"json":json}))' "$1"; }
post() { curl -sSf -X POST -H 'Content-Type: application/json' -d "$2" "$API$1"; }

echo "Waiting for API..."
for _ in {1..60}; do curl -sf "$API/health" >/dev/null && break; sleep 2; done

WS=$(post /v1/workspaces '{"title":"Smoke test"}' | get 'd["workspace_id"]')
for f in notes.txt:text notes.md:markdown; do
  JOB=$(curl -sSf -F "source_type=${f#*:}" -F "file=@api/samples/${f%:*}" "$API/v1/workspaces/$WS/sources/upload" | get 'd["job_id"]')
  STATUS=queued
  for _ in {1..120}; do
    STATUS=$(curl -sSf "$API/v1/jobs/$JOB" | get 'd["status"]')
    [ "$STATUS" = completed ] && break
    [ "$STATUS" = failed ] && { curl -sS "$API/v1/jobs/$JOB"; exit 1; }
    sleep 2
  done
  [ "$STATUS" = completed ] || { echo "Timed out waiting for $JOB"; exit 1; }
done

CODE=$(curl -s -o /dev/null -w '%{http_code}' "$API/exports/project_brief-$WS.md")
[ "$CODE" = 404 ] || { echo "The brief exists before approval"; exit 1; }
DECISIONS=$(curl -sSf "$API/v1/artifacts/$WS/review" | get 'json.dumps({"decisions":{c["claim_id"]:"approved" for c in d["claims"]}})')
post "/v1/artifacts/$WS/review/claims" "$DECISIONS" >/dev/null
post "/v1/artifacts/$WS/review" '{"decision":"approved","reviewer":"smoke test"}' >/dev/null
curl -sSf "$API/exports/project_brief-$WS.md"
echo "Smoke test passed for workspace $WS"
