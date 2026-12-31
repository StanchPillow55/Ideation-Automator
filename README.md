# research-ops-agent

Turns research documents into quoted claims, flags possible contradictions, stops for a human review, and only then writes a brief. The repository is still named Ideation-Automator, and the application is in `multimedia-sourcer/`.

You create a workspace and upload PDF, text or markdown files. The pipeline splits them into chunks, extracts claims and checks that each quote really occurs in its chunk. You approve or reject every claim. After approval it writes the brief, a list of follow-ups, a deck and a zip of everything.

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

GitHub runs the tests below and the smoke test above on every pull request. For the smoke test it starts the API with `tests/smoke_server.py`, which replaces Postgres, the queue and MinIO, so those are not tested there.

Without Docker, using Python 3.11 or 3.12:

```bash
cd multimedia-sourcer/api
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
```

These tests use a temporary SQLite file and replace object storage and the model with fakes. `docker compose exec api pytest -q` runs them on the real Postgres and MinIO.

## Limits

- **Next.js 14.2.35 still has published security warnings,** fixed only in the current Next.js 15.5 and 16 releases. Three are critical: each can let an attacker run code on the server. One affects servers hosted on Windows, so run the UI in Docker as above, not directly on Windows. The other two are in image resizing with the `sharp` package, which this UI does not install. Do not put the UI on a public address.
- **Only the text stored in a PDF is read.** Each claim from a PDF names its page, counted from the first page of the file. Scanned pages, pictures, and PDFs that need a password or use AES encryption are not read. Reading stops after 500 pages, 1,000,000 characters or two minutes. The review page, `evidence_review.json` and `followups.json` name the pages that were not read, and the pages with a picture and fewer than 200 characters. A picture on a page with more text is not mentioned.
- **Compare claims from a PDF with the page.** Tables and columns can come out in the wrong order, and a sentence that runs over the end of a page is split. Page numbers and repeated lines at the very top or bottom of a page (up to three lines) are kept apart from the sentences, unless a line that differs from page to page lies outside them. Other headings, headings with a page number in the middle, footnotes and page numbers in an unusual form can still end up inside one. Some fonts give wrong letters, which is reported only if the spaces are missing too.
- **Not verified:** a real model server. The full Docker stack ran on Windows on 2026-12-25 with a stand-in for the model, from upload through review to the final files.
- **Before you approve, wait until every upload of the workspace is done, and check that each source has claims or a note.** If a job fails or its worker is stopped, the review can be empty and still say "approved", and the brief lacks the new source. Upload another file to process all sources again, then review again.
- **One job at a time.** Two jobs of one workspace that overlap can lose a source, so `docker-compose.yml` starts the worker with `-c 1`. Run only one worker container.
- **Do not stop the worker during a job.** That job then says "running" for good. Uploads that were waiting stay "queued" for about an hour, then run by themselves and can withdraw an approval made in the meantime.
- `docker compose exec api pytest -q` leaves its test workspaces in the running stack.
- Embeddings are hashes, so they match identical text and not meaning. Nothing in the pipeline searches by them yet.
- At most 20 claims are kept per source. Without a model these are its first 20 sentences, so only the start of a long document is covered.
- The word-overlap rule misses most contradictions and can flag pairs that agree.
- There is no login. The compose file publishes ports on this machine only.
- A workspace and its artifact are the same database row (`slidepacks`), so a workspace has one current artifact.

## More

- [Product vision](docs/product/vision.md)
- [System overview](docs/architecture/system-overview.md)
- [Current state and next steps](docs/handoffs/current-state.md)
- [Decisions](docs/generated/DECISIONS.md)

MIT license, see [LICENSE](LICENSE).
