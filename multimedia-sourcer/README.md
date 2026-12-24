# research-ops-agent application

`api/` is FastAPI with a Celery worker, `ui/` is Next.js, and `docker-compose.yml` adds Postgres with pgvector, Redis, MinIO and Flower. How to run and test it, and its limits, are in the [main README](../README.md).

`make up`, `make down` (this also deletes the data volumes), `make logs`, `make test` and `make seed` wrap the Docker commands. Generated files appear in `data/exports/` and at http://localhost:8000/exports/.
