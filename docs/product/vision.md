# Product Vision

## Project framing

Governed Research Ops Agent turns uploaded research documents into traceable claims, contradiction flags, human-review checkpoints, and exportable artifacts. Deploying a cloud-native governed workflow on AMD Instinct MI300X VMs provides a scalable foundation for enterprise research operations, delivering high-performance inference and complex composition without relying on local hardware.

## Target users

- **Research leads:** Need sourced briefs, contradictions, and reviewable evidence before decisions.
- **Analysts:** Need a repeatable workflow for extracting claims from PDFs, text notes, and markdown.
- **Hackathon judges/demo reviewers:** Need to see a workflow-shaped product, not a chat interface.
- **Future enterprise reviewers:** Need provenance, review gates, and audit-friendly artifacts.

## Core workflow

1. Create a workspace.
2. Upload research sources: PDF, plain text, or markdown.
3. Extract document text and persist chunks.
4. Embed/index chunks for retrieval.
5. Extract claims into JSON-schema-shaped records.
6. Attach provenance to every generated claim.
7. Verify citations against source chunks.
8. Run contradiction detection across sources.
9. Present evidence for human approval or rejection.
10. Compose final brief only after review approval.
11. Export artifacts.

## Non-goals

- **Not a generic chatbot:** No open-ended chat-first UX for the MVP.
- **Not broad research document ingestion:** Instagram, YouTube, web scraping, DOCX, PPTX-as-source, and audio are out of scope for now.
- **Not custom ROCm serving:** The API assumes an OpenAI-compatible vLLM endpoint.
- **Not enterprise-complete governance:** MVP focuses on visible gates, provenance, and artifact shape.
- **Not schema redesign first:** Current work should stabilize demo flow before deeper data-model cleanup.

## Deliverables and artifacts

- **`literature_matrix.csv`:** Side-by-side comparison of claims across uploaded sources.
- **`contradictions.md`:** Markdown report showing where sources disagree.
- **`evidence_review.json`:** Structured claim, citation, and confidence payload for review UI.
- **`project_brief.md`:** Final composed brief generated after human approval.
- **`followups.json`:** Structured follow-up questions or tasks.
- **`brief_deck.pptx`:** Optional deck export if time permits.
- **`artifact_bundle.zip`:** Optional bundled export if time permits.

## Demo story for judges

A user uploads two or three research documents into a workspace. The system extracts chunks, identifies sourced claims, flags contradictions, and stops at a review gate. The reviewer approves the evidence payload. Only then does the system generate a final project brief and downloadable artifacts. The demo should make the provenance chain visible from artifact back to claim and source chunk.

## Difference from a generic research chatbot

The product is workflow/artifact-shaped. It produces durable records, review states, citations, contradiction reports, and exports. The important unit is not a chat message; it is a claim with provenance moving through a governed pipeline toward approved artifacts.
