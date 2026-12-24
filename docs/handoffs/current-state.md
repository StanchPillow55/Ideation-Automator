# Current State Handoff

## Current repo status

The repository is a local hackathon fork now identified as `research-ops-agent`. The active application still lives under `multimedia-sourcer/`, but top-level docs and safe visible product language have been shifted toward a governed research workflow. This was a terminology cleanup, not a full persistence or schema migration.

The current app has:

- **FastAPI backend:** Present.
- **Celery pipeline:** Present.
- **Redis queue:** Present in Docker Compose.
- **PostgreSQL + pgvector:** Present in Docker Compose and SQLAlchemy model usage.
- **S3-compatible object storage:** MinIO present in Docker Compose.
- **Next.js frontend shell:** Present.
- **Job/status tracking:** Present.
- **Export skeleton:** Present.

## Inherited from local Ideation-Automator base

- Compact app layout under `multimedia-sourcer/`.
- FastAPI app with `/health`, source routes, pipeline routes, workspace alias routes, document/chunk read routes, `/v1/artifacts` as the forward artifact alias, and `/v1/packs` retained for compatibility.
- SQLAlchemy models for documents, chunks, claims, jobs, and inherited slide-pack-style exports.
- The `SlidePack` model, `slidepacks` table, and internal `pack_id` field remain unchanged for safety.
- Celery task that runs a simple ingest -> normalize -> embed -> analyze -> compose -> export flow.
- Next.js shell with sources, jobs, and artifacts view/artifacts-style pages.
- Docker Compose for API, worker, Redis, Postgres/pgvector, MinIO, Flower, and UI.

## Already stripped or disabled

- **Disabled source types:** web, YouTube, DOCX, PPTX-as-source, audio, Instagram.
- **MVP source types:** PDF, text, and markdown.
- **Markdown ingestion:** Markdown is implemented as a distinct source kind and reuses the existing text-like ingestion path. YAML frontmatter remains raw text.
- **Removed active web scraping path:** No active trafilatura/requests ingestion branch remains in the MVP ingestion service.
- **Removed active YouTube path:** No transcript-specific branch remains.
- **UI source selector:** Reduced to PDF, text, and markdown.
- **Product copy:** Top-level copy moved away from inherited media/content-creation positioning.

## Current MVP scope

The MVP should prioritize a stable demo over completeness:

1. Upload PDF, text, or markdown sources.
2. Create source/document records.
3. Extract or stub text and persist chunks.
4. Embed/index chunks.
5. Extract schema-shaped claims with provenance.
6. Show evidence for review.
7. Block final brief until approval.
8. Generate contradiction report and final artifacts.

Required artifacts:

- **`literature_matrix.csv`:** Claim comparison table across sources.
- **`contradictions.md`:** Explicit source disagreement report.
- **`evidence_review.json`:** Structured claim/citation/confidence payload for review.
- **`project_brief.md`:** Final approved brief.
- **`followups.json`:** Follow-up tasks/questions.
- **`brief_deck.pptx`:** Optional.
- **`artifact_bundle.zip`:** Optional.

## Immediate next 5 tickets

1. **Replace PDF stub extraction:** Current PDF ingestion is structurally wired but still returns stub text.
2. **Define durable workspace persistence:** Current `workspace_id` is an alias over existing pack-style persistence, not a true workspace table.
3. **Add stable workspace/source ownership:** Current workspace source membership is temporary and alias-based through existing references.
4. **Define JSON schemas for claim extraction and evidence review:** Add strict Pydantic schemas before wiring LLM calls.
5. **Add review gate state machine:** Implement pending/approved/rejected states and block final export until approval.

## Known open questions and risks

- **Repo layout mismatch:** Desired future layout is `apps/web` and `apps/api`, but current app remains under `multimedia-sourcer/`.
- **PDF extraction depth:** Current PDF ingestion is still stubbed and returns placeholder extracted text.
- **Markdown support:** Markdown is implemented as an MVP source type through the text-like ingestion path.
- **File size limits:** No upload file size limit is currently enforced.
- **Chunk stability:** Chunk IDs are not stable across reruns because pipeline normalization deletes and recreates chunks.
- **Review gate not complete:** Current pipeline copy references review, but enforcement still needs implementation.
- **Contradiction artifacts not complete:** Need explicit contradiction pass and `contradictions.md` output.
- **Schema-first LLM not complete:** LLM outputs must be validated before persistence.
- **AMD endpoint not wired:** Backend should use configurable OpenAI-compatible vLLM endpoint; do not add custom ROCm serving code.
- **Generated files:** Python verification may have produced `__pycache__` directories that should not be committed.
- **UI local types:** IDE TypeScript errors currently indicate frontend dependencies/types may not be installed locally.

## Terminology pass status

- **Complete for safe surfaces:** UI labels, alignment docs, generated docs, API title/tags, and forward-facing artifact terminology were updated where low risk.
- **Forward alias added:** `/v1/artifacts` exists for the research workflow language.
- **Workspace aliases added:** `GET /v1/workspaces`, `GET /v1/workspaces/{workspace_id}`, and `POST /v1/workspaces` exist.
- **Workspace-scoped source routes added:** `POST /v1/workspaces/{workspace_id}/sources/upload` and `GET /v1/workspaces/{workspace_id}/sources` exist.
- **Document read routes added:** `GET /v1/documents/{document_id}` and `GET /v1/documents/{document_id}/chunks` exist.
- **Compatibility route retained:** `/v1/packs` still exists so existing callers do not break.
- **Internal ID retained:** Responses include `artifact_id`, but `pack_id` still exists internally and may still appear in compatibility payloads.
- **Persistence unchanged:** `SlidePack` and the `slidepacks` table were not renamed.
- **Not a full migration:** Database schema, migrations, Celery routing, durable identifiers, and deep pipeline stage names were intentionally not rewritten.
- **Workspace persistence alias:** `workspace_id` is still an alias over existing pack-style persistence, not a true workspace table.
- **Upload enqueue behavior:** Workspace-scoped uploads currently enqueue the existing full `run_pipeline` task.

## Compatibility debt

- **Pack/artifact dual naming:** API and UI now expose artifact language, but internal route module names, model names, and `pack_id` remain inherited.
- **Workspace alias naming:** Workspace routes exist, but `workspace_id` maps to existing `pack_id` persistence.
- **Temporary source ownership:** Workspace-scoped source ownership is alias-based through existing references rather than a real source/workspace foreign key.
- **Persistence naming:** `SlidePack` and `slidepacks` should eventually be migrated to artifact terminology with an explicit migration plan.
- **Pipeline stage naming:** Some internal stage/status names may still reflect inherited wording and should only change with compatibility handling.
- **Chunk identity instability:** Chunk IDs should not be treated as durable across reruns until chunk persistence is made stable.
- **Upload safety:** No file size limit is enforced yet.
- **PDF extraction:** PDF ingestion remains a stub and should be replaced before demos that require real PDF content.
- **Generated docs drift risk:** Generated docs were terminology-cleaned manually and may need regeneration or replacement with source-of-truth docs later.

## Local boot commands

Run from `multimedia-sourcer/`:

```bash
docker compose config
```

```bash
docker compose up --build
```

API health check:

```bash
curl http://localhost:8000/health
```

Workspace and source smoke checks:

```bash
curl -X POST http://localhost:8000/v1/workspaces \
  -H "Content-Type: application/json" \
  -d '{"title":"Local Verification Workspace","thesis":"Smoke test workspace"}'
```

```bash
curl -X POST http://localhost:8000/v1/workspaces/WORKSPACE_ID/sources/upload \
  -F source_type=markdown \
  -F file=@api/samples/notes.md
```

```bash
curl http://localhost:8000/v1/workspaces/WORKSPACE_ID/sources
```

```bash
curl http://localhost:8000/v1/documents/DOCUMENT_ID
```

```bash
curl http://localhost:8000/v1/documents/DOCUMENT_ID/chunks
```

Artifact compatibility checks:

```bash
curl http://localhost:8000/v1/artifacts
```

```bash
curl http://localhost:8000/v1/packs
```

UI should be available at:

```text
http://localhost:3000
```

Optional backend syntax check:

```bash
python3 -m py_compile api/app.py api/models.py api/services/ingestion.py api/routers/sources.py api/tasks.py api/db.py api/services/export.py
```

Optional UI install/build:

```bash
cd ui
npm install
npm run build
```
