# Agent Transfer Handoff

## Project
Governed Research Ops Agent

## Goal
Turn uploaded research sources into traceable evidence, contradiction flags,
human review gates, and exportable artifacts.

## Current stack
- Next.js frontend
- FastAPI API
- Celery + Redis
- PostgreSQL + pgvector
- S3-compatible storage
- AMD MI300X cloud VM running vLLM via OpenAI-compatible endpoint

## Non-negotiables
- Workflow/artifact-shaped, not chat-shaped
- Every generated claim must have provenance
- Human review gate before final export
- JSON-schema-first LLM outputs
- Persistent state lives outside AMD GPU VM

## Completed work
- Alignment docs created:
  - docs/product/vision.md
  - docs/architecture/system-overview.md
  - docs/handoffs/current-state.md
- Safe terminology pass completed
- /v1/artifacts exists as alias to artifacts view
- /v1/packs remains for compatibility
- markdown source type implemented
- workspace alias layer implemented
- workspace-scoped source upload implemented
- document read route implemented
- document chunks read route implemented

## Important current realities
- active app path is still multimedia-sourcer/
- workspace_id is currently alias-based, not a true workspace table
- SlidePack, slidepacks, pack_id remain intentionally unchanged
- workspace upload currently enqueues existing full run_pipeline
- source-to-workspace ownership is temporary/alias-based
- chunk IDs are recreated on reruns
- no file size limit enforced
- PDF ingestion may still be stubbed

## Existing/new routes
- GET /v1/workspaces
- GET /v1/workspaces/{workspace_id}
- POST /v1/workspaces
- POST /v1/workspaces/{workspace_id}/sources/upload
- GET /v1/workspaces/{workspace_id}/sources
- GET /v1/documents/{document_id}
- GET /v1/documents/{document_id}/chunks
- GET /v1/artifacts
- GET /v1/packs

## Architectural debt
- workspace is alias-based
- pack_id remains internal compatibility ID
- source ownership is not normalized
- current full pipeline runs on upload
- export/pipeline naming debt remains
- generated docs may drift from real code

## Fragile files
- multimedia-sourcer/api/models.py
- multimedia-sourcer/api/tasks.py
- multimedia-sourcer/api/routers/pipelines.py
- multimedia-sourcer/api/services/export.py
- multimedia-sourcer/api/db.py

## Safest change zones
- docs
- additive read-only routes
- frontend labels/pages
- additive response aliases

## Next tickets
1. 11A read-only frontend audit for minimal demo UI
2. 11B minimal demo browser UI
3. artifact detail/download audit if needed

## Hard stop rule
Do not continue past a ticket. If blocked, report blocker and smallest manual decision needed.
