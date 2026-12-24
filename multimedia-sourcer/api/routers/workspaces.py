import os
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from db import SessionLocal
from models import Claim, Document, Job, SlidePack, SourceType
from routers.claims import claim_payload
from tasks import run_pipeline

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


def source_payload(d: Document):
    return {
        "source_id": d.id,
        "document_id": d.id,
        "id": d.id,
        "source_type": d.source_type.value,
        "url_or_path": d.url_or_path,
        "language": d.language,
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
    return [source_payload(by_id[doc_id]) for doc_id in doc_ids if doc_id in by_id]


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
    p = db.get(SlidePack, workspace_id)
    if not p:
        raise HTTPException(status_code=404, detail="Workspace not found")
    if source_type not in {SourceType.pdf, SourceType.text, SourceType.markdown}:
        raise HTTPException(status_code=400, detail="Only pdf, text, and markdown sources are supported for this MVP")
    path = url
    if file:
        os.makedirs("/data/uploads", exist_ok=True)
        dest = os.path.join("/data/uploads", file.filename)
        with open(dest, "wb") as f:
            f.write(await file.read())
        path = dest
    if not path:
        raise HTTPException(status_code=400, detail="Provide url or file")
    d = Document(source_type=source_type, url_or_path=path, language="en")
    db.add(d)
    db.commit()
    db.refresh(d)
    refs = list(p.references or [])
    refs.append({"doc_id": d.id, "source_type": d.source_type.value, "url_or_path": d.url_or_path})
    p.references = refs
    job = Job(source_ids=[d.id], status="queued", stages={k: "pending" for k in ["ingest", "normalize", "embed", "analyze", "synthesize", "export"]})
    db.add(p)
    db.add(job)
    db.commit()
    db.refresh(job)
    run_pipeline.delay(job.job_id, [d.id], {"workspace_id": workspace_id, "pack_id": p.pack_id})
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
