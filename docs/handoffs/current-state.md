# Current state

The application is in `multimedia-sourcer/`. The workflow in the [product vision](../product/vision.md) works for text and markdown sources: upload, chunks, quoted claims, citation check, contradiction pass, human review, and final files. How to run it and what is unverified is in the [README](../../README.md).

## Kept on purpose

- `SlidePack`, the `slidepacks` table, `pack_id` and `/v1/packs` stay for compatibility. `/v1/artifacts` and `/v1/workspaces` are the forward names for the same row.
- A workspace's sources are listed in that row's `references`, not in a separate table.
- Web, YouTube, DOCX, PPTX, audio and Instagram sources are disabled.

## Next

1. Add TypeScript and its type packages to `ui/package.json`, so the UI image builds.
2. Choose a PDF parser and replace `fetch_pdf_stub` in `api/services/ingestion.py`.
3. Start the whole Docker stack and run `scripts/e2e_smoke.sh`.
4. Try a real model server, and compare its claims with the verbatim ones.
5. Give workspaces their own table if one workspace must hold several artifacts. This needs a migration.
6. Replace the hash embeddings, once something searches by them.

There is no migration tool. New tables are created at startup, but changes to existing tables are not applied.
