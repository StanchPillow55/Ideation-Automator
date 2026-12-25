# research-ops-agent

Turns research documents into quoted claims, flags possible contradictions, stops for a human review, and only then writes a brief. The repository is still named Ideation-Automator, and the application is in `multimedia-sourcer/`.

You create a workspace and upload text or markdown files. The pipeline splits them into chunks, extracts claims and checks that each quote really occurs in its chunk. You approve or reject every claim. After approval it writes the brief, a list of follow-ups, a deck and a zip of everything.

## Run

You need Docker.

```bash
cd multimedia-sourcer
docker compose up --build -d
bash scripts/e2e_smoke.sh      # uploads samples, approves them and prints the brief
```

The UI is at http://localhost:3000 and the API docs are at http://localhost:8000/docs. The defaults suit local use; copy `.env.example` to `.env` to change them.

To have a language model propose claims and contradictions, set `LLM_BASE_URL`, `LLM_MODEL` and, if needed, `LLM_API_KEY` for any OpenAI-compatible server such as vLLM. Without one, claims are sentences copied from the source, and contradictions come from a word-overlap rule.

## Test

Without Docker, using Python 3.11 or 3.12:

```bash
cd multimedia-sourcer/api
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
```

These tests use a temporary SQLite file and replace object storage and the model with fakes. `docker compose exec api pytest -q` runs them on the real Postgres and MinIO.

## Limits

- **The UI image does not build yet.** `ui/package.json` lists no TypeScript, so Next.js installs the newest release, which it cannot use. Adding `typescript@5.9.3`, `@types/react@18` and `@types/node` as dev dependencies fixes it: the UI was built and used that way in a temporary copy.
- **PDF text is not read.** The project lists no PDF parser. A PDF is stored and listed as a source without text, and it produces no claims.
- **Not verified:** the full Docker stack (only `docker compose config` was checked), a live Celery worker, MinIO, pgvector's own column type, and a real model server.
- Embeddings are hashes, so they match identical text and not meaning. Nothing in the pipeline searches by them yet.
- The word-overlap rule misses most contradictions and can flag pairs that agree.
- There is no login. The compose file publishes ports on this machine only.
- A workspace and its artifact are the same database row (`slidepacks`), so a workspace has one current artifact.

## More

- [Product vision](docs/product/vision.md)
- [System overview](docs/architecture/system-overview.md)
- [Current state and next steps](docs/handoffs/current-state.md)
- [Decisions](docs/generated/DECISIONS.md)

MIT license, see [LICENSE](LICENSE).
