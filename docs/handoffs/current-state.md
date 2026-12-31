# Current state

The application is in `multimedia-sourcer/`. The workflow in the [product vision](../product/vision.md) works for PDF, text and markdown sources: upload, chunks, quoted claims, citation check, contradiction pass, human review, and final files. How to run it and what is unverified is in the [README](../../README.md).

## Kept on purpose

- `SlidePack`, the `slidepacks` table, `pack_id` and `/v1/packs` stay for compatibility. `/v1/artifacts` and `/v1/workspaces` are the forward names for the same row.
- A workspace's sources are listed in that row's `references`, not in a separate table.
- Web, YouTube, DOCX, PPTX, audio and Instagram sources are disabled.

## Next

1. Move the UI to a current Next.js 15.5 or 16 release, and `postcss` to 8.5.23 or later. The security warnings that remain in Next.js 14.2.35 are fixed only there. Next.js 15.5.31 still brings an older `postcss`, which `npm audit` flags; 16.5.3 does not.
2. Decide whether scanned PDFs and PDFs with AES encryption must be read. Both need another package: a text recognition program for scans, and `cryptography` for AES.
3. Make jobs safe. Keep the old claims until a new run has finished, skip a job whose source list is older than the workspace's, and mark the job of a stopped worker as failed. Give each job its own output files, because two jobs of one workspace write the same ones. Show on the workspace page which sources no job has finished.
4. Decide about MinIO. Its project is archived, so the images now come from Chainguard, fixed to one version. The API only writes to MinIO and never reads from it, so it could also be removed.
5. Try a real model server, and compare its claims with the verbatim ones.
6. Give workspaces their own table if one workspace must hold several artifacts. This needs a migration.
7. Replace the hash embeddings, once something searches by them.

There is no migration tool. New tables are created at startup, but changes to existing tables are not applied. Reading PDFs needed no such change. A PDF uploaded before then is read when another file is added to its workspace. A run from the Jobs page puts its results in a new workspace and does not update the review state, contradictions or files of the old one.
