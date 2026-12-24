# research-ops-agent (MVP)
FastAPI+Celery+Postgres/pgvector+Redis+MinIO+Next.js via Docker Compose. Supports PDF and plain-text research sources for now. Start: docker compose up --build -d; seed: bash scripts/e2e_smoke.sh; tests: docker compose exec api pytest -q; artifacts: ./data/exports & http://localhost:8000/exports/
