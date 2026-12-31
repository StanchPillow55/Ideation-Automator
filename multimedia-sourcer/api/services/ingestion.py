"""Turn a stored source into plain text.

Only the text layer of a PDF is read. What could not be read is kept as a note in
`Document.media`, and the pipeline never makes claims from a source without text.
"""
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from services import pdf_text

# Stored as the text of every PDF before PDFs were read; such rows stay until the pipeline runs again.
STUB_PREFIX = "Stub extracted text from PDF file:"
UPLOADS_DIR = os.getenv("UPLOADS_DIR", "/data/uploads")
SAMPLES_DIR = str(Path(__file__).resolve().parent.parent / "samples")


def allowed_path(path: str) -> Path:
    """Resolve a server-side path; only uploads and bundled samples may be read."""
    resolved = Path(path).resolve()
    for root in (UPLOADS_DIR, SAMPLES_DIR):
        if resolved.is_relative_to(Path(root).resolve()):
            return resolved
    raise ValueError("Source path must be an uploaded file or a bundled sample")


def fetch_text(path: str) -> str:
    return allowed_path(path).read_text(encoding="utf-8", errors="replace")


def ingest_by_type(source_type: str, url_or_path: str) -> Tuple[str, str, List[Dict]]:
    """Return the text, its language and what `Document.media` should say about missing text."""
    st = source_type.lower()
    if st == "pdf":
        text, note = pdf_text.read_pdf(str(allowed_path(url_or_path)))
        return text, "en", [{"note": note, "has_text": bool(text)}] if note else []
    if st in {"text", "markdown"}:
        return fetch_text(url_or_path), "en", []
    raise ValueError(f"Unsupported source type: {source_type}")


def pages(source_type: str, text: str) -> List[Tuple[Optional[int], str]]:
    """Split a PDF's text into numbered pages, the first page of the file being 1. Other sources have none."""
    if source_type == "pdf":
        return list(enumerate(text.split(pdf_text.PAGE_BREAK), 1))
    return [(None, text)]


def source_notes(docs) -> List[Dict]:
    """What a reviewer must know about sources whose text is missing or incomplete."""
    out = []
    for d in docs:
        found = d.media or []
        if (d.raw_text or "").startswith(STUB_PREFIX):
            found = [{"note": "PDFs were not read when this one was added. Add another file to this workspace to "
                              "have it read, or upload the PDF again in a new workspace.",
                      "has_text": False}]
        for m in found:
            out.append({"document_id": d.id, "source": os.path.basename(d.url_or_path or ""),
                        "has_text": m["has_text"], "note": m["note"]})
    return out
