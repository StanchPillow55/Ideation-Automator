"""Tests use DATABASE_URL and MINIO_ENDPOINT when set (as in the api container).

Without them they run on a temporary SQLite file with object storage switched off.
"""
import os
import sys
import tempfile
from pathlib import Path

import pytest
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
_tmp = tempfile.mkdtemp(prefix="research-ops-tests-")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_tmp}/test.db")
os.environ["EXPORTS_DIR"] = os.path.join(_tmp, "exports")
os.environ["UPLOADS_DIR"] = os.path.join(_tmp, "uploads")
os.environ.pop("LLM_BASE_URL", None)


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(element, compiler, **kw):
    return "JSON"


@pytest.fixture(autouse=True)
def _no_outside_services(monkeypatch):
    """Nothing is queued to a real broker; tests call run_pipeline directly."""
    import tasks
    from services import export

    monkeypatch.setattr(tasks.run_pipeline, "delay", lambda *a, **k: None)
    if not os.getenv("MINIO_ENDPOINT"):
        monkeypatch.setattr(export, "upload_to_minio", lambda path: path)
        monkeypatch.setattr(export, "delete_from_minio", lambda key: None)
