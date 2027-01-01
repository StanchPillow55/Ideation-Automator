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
          -> optional OpenAI-compatible model endpoint (planned host: AMD MI300X with vLLM)
```

## Component split

- **Frontend:** Next.js shell for workspace, sources, jobs, review, and artifacts screens.
- **Backend API:** FastAPI owns request validation, source records, job creation, review actions, and artifact endpoints.
- **Worker pipeline:** Celery executes ingestion, normalization, chunking, embedding, extraction, contradiction, composition, and export jobs.
- **Database:** PostgreSQL stores durable application state. pgvector stores or indexes embeddings for retrieval.
- **Object storage:** S3-compatible storage holds uploaded source files and generated artifacts.
- **Queue:** Redis backs Celery job dispatch and worker coordination.
- **Inference:** optional. `LLM_BASE_URL` selects an OpenAI-compatible endpoint; the planned host is an AMD MI300X cloud VM running vLLM. This has only been tested with a fake server.

## Pipeline stages

The job record uses these names (`api/tasks.py`):

- **ingest:** Read text and markdown sources, and the text layer of PDFs page by page. PDFs are read in a separate process with limits on pages, characters, time and memory (`api/services/pdf_text.py`). What could not be read is noted in the document's `media` field and shown to the reviewer.
- **normalize:** Split text into chunks of up to 300 characters at sentence and line ends. A chunk never spans two PDF pages. Chunk and claim ids are derived from content, so they survive a rerun.
- **embed:** Store an embedding per chunk. It is a hash placeholder, not a semantic embedding.
- **analyze:** Extract claims, each with a quote and its position in a chunk. A claim from a PDF also stores its page in `support_span`, and its citation ends with the page, for example `p. 3`. Model output must match a Pydantic schema, and a claim whose quote is not in the chunk is dropped.
- **verify:** Re-check every stored quote against its chunk. A mismatch fails the job.
- **contradictions:** Record possible disagreements between claims of different documents.
- **synthesize:** Group the claims by source.
- **export:** Write `literature_matrix.csv`, `contradictions.md`, `evidence_review.json`, and slides, PDF and HTML marked as drafts. Then replace the old chunks and claims, reset the review to pending, and remove the old files.
- **review:** Wait for a person. This happens in the API and UI, not in the worker.

A run keeps its results in memory until the last step. That step replaces the old evidence in one database transaction, so a run that fails or is stopped changes nothing a reviewer sees, except that it withdraws an approval. Each job writes files with its own id in their names.

A job has one of these states:

- **queued:** Waiting for the worker. Only one run can take a job, so a job that the queue delivers twice runs once.
- **running:** Taken by a worker. When a worker starts, it marks a job that was left in this state as failed.
- **completed:** The workspace shows this job's evidence.
- **failed:** The old evidence is still there. `error` says why.
- **skipped:** A source was added after this job was created. The job of that later upload reads all sources, so this one changes nothing.

Uploads, reviews and the last step of a run lock the workspace row first and its review second, so none of them can overwrite another.

## Review gate

Every claim must be approved or rejected before the evidence can be approved. Approval writes `project_brief.md`, `followups.json`, `brief_deck.pptx` and `artifact_bundle.zip` from the approved claims. Changing a decision, adding a source or running the pipeline again withdraws those files, and so does a run that fails. On disk each name carries the artifact id, for example `project_brief-<id>.md`.

## AMD MI300X inference boundary

The AMD cloud VM is inference-only. It should not own persistent application state. Uploaded files, database records, embeddings, review decisions, jobs, and artifacts live outside the GPU VM in Postgres, pgvector, Redis, and S3-compatible storage.

The MI300X target provides 192GB VRAM. The architecture can assume enough capacity for a large reasoning model without designing the MVP around aggressive quantization or custom memory-saving kernels.

## vLLM endpoint assumption

The backend should call an OpenAI-compatible API served by vLLM. Do not build custom ROCm kernel code, custom PyTorch serving scripts, or MI300X-specific model servers inside the FastAPI app. Treat inference as a configurable remote endpoint with standard OpenAI-style request/response semantics.

## Current implementation note

The inherited local app currently has a compact FastAPI/Celery/Next.js layout under `multimedia-sourcer/`, not the final proposed `apps/web` and `apps/api` monorepo layout. The next work should converge toward the target shape only when it improves demo stability.
