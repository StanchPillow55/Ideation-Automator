"""Turn a stored source into plain text.

PDF text extraction is NOT implemented: the project lists no PDF parser. A PDF is
recorded as a source with a marker text, and the pipeline never makes claims from it.
"""
import os
from pathlib import Path
from typing import Tuple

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


def fetch_pdf_stub(path: str) -> str:
    return f"{STUB_PREFIX} {os.path.basename(path)}."


def is_stub(text: str) -> bool:
    return (text or "").startswith(STUB_PREFIX)


def fetch_text(path: str) -> str:
    return allowed_path(path).read_text(encoding="utf-8", errors="replace")


def ingest_by_type(source_type: str, url_or_path: str) -> Tuple[str, str]:
    st = source_type.lower()
    if st == "pdf":
        allowed_path(url_or_path)
        return fetch_pdf_stub(url_or_path), "en"
    if st in {"text", "markdown"}:
        return fetch_text(url_or_path), "en"
    raise ValueError(f"Unsupported source type: {source_type}")
