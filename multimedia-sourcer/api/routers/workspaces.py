from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from sqlalchemy.orm import Session

from db import SessionLocal
from models import ArtifactReview, Claim, Document, Job, SlidePack, SourceType
from routers.claims import claim_payload
from services.uploads import source_path
from tasks import STAGES, remove_copies, run_pipeline, withdraw

router = APIRouter()


class WorkspaceCreate(BaseModel):
    title: Optional[str] = None
    thesis: Optional[str] = None


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def workspace_payload(p: SlidePack):
    return {
        "workspace_id": p.pack_id,
        "artifact_id": p.pack_id,
        "pack_id": p.pack_id,
        "title": p.title,
        "thesis": p.thesis,
        "sections": p.sections,
        "references": p.references,
        "exports": p.exports,
        "created_at": p.created_at.isoformat(),
    }


def source_payload(d: Document, read: bool = False):
    return {
        "source_id": d.id,
        "document_id": d.id,
        "id": d.id,
        "source_type": d.source_type.value,
        "url_or_path": d.url_or_path,
        "language": d.language,
        "read": read,
        "created_at": d.created_at.isoformat(),
    }


@router.get("/workspaces")
def list_workspaces(db: Session = Depends(get_db)):
    ps = db.query(SlidePack).order_by(SlidePack.created_at.desc()).limit(50).all()
    return [workspace_payload(p) for p in ps]


@router.get("/workspaces/{workspace_id}")
def get_workspace(workspace_id: str, db: Session = Depends(get_db)):
    p = db.get(SlidePack, workspace_id)
    if not p:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace_payload(p)


@router.get("/workspaces/{workspace_id}/sources")
def list_workspace_sources(workspace_id: str, db: Session = Depends(get_db)):
    p = db.get(SlidePack, workspace_id)
    if not p:
        raise HTTPException(status_code=404, detail="Workspace not found")
    refs = p.references or []
    doc_ids = [r.get("doc_id") for r in refs if isinstance(r, dict) and r.get("doc_id")]
    if not doc_ids:
        return []
    docs = db.query(Document).filter(Document.id.in_(doc_ids)).all()
    by_id = {d.id: d for d in docs}
    unread = {r["doc_id"] for r in refs if r.get("read") is False}
    return [source_payload(by_id[doc_id], doc_id not in unread) for doc_id in doc_ids if doc_id in by_id]


@router.get("/workspaces/{workspace_id}/claims")
def list_workspace_claims(workspace_id: str, db: Session = Depends(get_db)):
    p = db.get(SlidePack, workspace_id)
    if not p:
        raise HTTPException(status_code=404, detail="Workspace not found")
    refs = p.references or []
    doc_ids = [r.get("doc_id") for r in refs if isinstance(r, dict) and r.get("doc_id")]
    if not doc_ids:
        return {"workspace_id": p.pack_id, "artifact_id": p.pack_id, "pack_id": p.pack_id, "claims": []}
    claims = db.query(Claim).filter(Claim.doc_id.in_(doc_ids)).all()
    return {
        "workspace_id": p.pack_id,
        "artifact_id": p.pack_id,
        "pack_id": p.pack_id,
        "claims": [claim_payload(cl) for cl in claims],
    }


@router.post("/workspaces/{workspace_id}/sources/upload")
async def upload_workspace_source(
    workspace_id: str,
    source_type: SourceType = Form(...),
    url: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
):
    if not db.get(SlidePack, workspace_id):
        raise HTTPException(status_code=404, detail="Workspace not found")
    path = await source_path(url, file)
    # Waiting for a lock on the server's main thread would stop every other request, also the one that holds the lock.
    return await run_in_threadpool(_add_source, db, workspace_id, source_type, path)


def _add_source(db: Session, workspace_id: str, source_type: SourceType, path: str):
    # Lock the row until the list is saved: two uploads at once would otherwise overwrite each other's source.
    p = db.get(SlidePack, workspace_id, with_for_update=True, populate_existing=True)
    d = Document(source_type=source_type, url_or_path=path, language="en")
    db.add(d)
    db.flush()
    p.references = [*(p.references or []), {
        "doc_id": d.id, "source_type": d.source_type.value, "url_or_path": d.url_or_path, "read": False,
    }]
    source_ids = [r["doc_id"] for r in p.references]
    # An approval covers the sources that were there when it was given.
    review = db.get(ArtifactReview, workspace_id, with_for_update=True)
    withdrawn = review is not None and review.state == "approved"
    if withdrawn:
        withdraw(p, review)
    job = Job(source_ids=source_ids, status="queued", stages={k: "pending" for k in STAGES}, result={"pack_id": workspace_id})
    db.add(job)
    db.commit()
    if withdrawn:
        remove_copies(workspace_id)
    run_pipeline.delay(job.job_id, source_ids, {"pack_id": p.pack_id})
    return {
        "workspace_id": p.pack_id,
        "artifact_id": p.pack_id,
        "pack_id": p.pack_id,
        "source_id": d.id,
        "document_id": d.id,
        "job_id": job.job_id,
        "status": job.status,
        "source": source_payload(d),
    }


@router.post("/workspaces")
def create_workspace(req: WorkspaceCreate, db: Session = Depends(get_db)):
    p = SlidePack(
        title=req.title or "Research Workspace",
        thesis=req.thesis or "Workspace for traceable research evidence and artifacts.",
        sections=[],
        references=[],
        exports={},
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return workspace_payload(p)
