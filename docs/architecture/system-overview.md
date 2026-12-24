# System Overview

## High-level component diagram

```text
Browser / Next.js UI
  -> FastAPI API
      -> PostgreSQL + pgvector
      -> S3-compatible object storage
      -> Redis queue
      -> Celery workers
          -> PostgreSQL + pgvector
          -> S3-compatible object storage
          -> AMD MI300X vLLM endpoint
```

## Component split

- **Frontend:** Next.js shell for workspace, sources, jobs, review, and artifacts screens.
- **Backend API:** FastAPI owns request validation, source records, job creation, review actions, and artifact endpoints.
- **Worker pipeline:** Celery executes ingestion, normalization, chunking, embedding, extraction, contradiction, composition, and export jobs.
- **Database:** PostgreSQL stores durable application state. pgvector stores or indexes embeddings for retrieval.
- **Object storage:** S3-compatible storage holds uploaded source files and generated artifacts.
- **Queue:** Redis backs Celery job dispatch and worker coordination.
- **Inference:** AMD MI300X cloud VM runs vLLM behind an OpenAI-compatible endpoint.

## Pipeline stages

```text
ingest
  -> normalize
  -> chunk
  -> embed/index
  -> extract claims
  -> verify citations
  -> contradiction pass
  -> human checkpoint
  -> compose brief
  -> export artifacts
```

## Stage responsibilities

- **Ingest:** Accept MVP source types: PDF, plain text, markdown.
- **Normalize:** Convert source content into plain document text and metadata.
- **Chunk:** Split document text into retrievable spans with source references.
- **Embed/index:** Persist embeddings and make chunks retrievable.
- **Extract claims:** Produce JSON-schema-first claim records from retrieved source context.
- **Verify citations:** Ensure every generated claim points back to source/chunk evidence.
- **Contradiction pass:** Compare claims across sources and produce explicit disagreement records.
- **Human checkpoint:** Block final brief/export until evidence is approved or rejected.
- **Compose brief:** Generate `project_brief.md` only after approval.
- **Export artifacts:** Write CSV, markdown, JSON, and optional deck/bundle outputs.

## AMD MI300X inference boundary

The AMD cloud VM is inference-only. It should not own persistent application state. Uploaded files, database records, embeddings, review decisions, jobs, and artifacts live outside the GPU VM in Postgres, pgvector, Redis, and S3-compatible storage.

The MI300X target provides 192GB VRAM. The architecture can assume enough capacity for a large reasoning model without designing the MVP around aggressive quantization or custom memory-saving kernels.

## vLLM endpoint assumption

The backend should call an OpenAI-compatible API served by vLLM. Do not build custom ROCm kernel code, custom PyTorch serving scripts, or MI300X-specific model servers inside the FastAPI app. Treat inference as a configurable remote endpoint with standard OpenAI-style request/response semantics.

## Current implementation note

The inherited local app currently has a compact FastAPI/Celery/Next.js layout under `research document-sourcer/`, not the final proposed `apps/web` and `apps/api` monorepo layout. The next work should converge toward the target shape only when it improves demo stability.
