from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from db import SessionLocal
from models import Chunk, Document

router = APIRouter()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def document_payload(d: Document):
    return {
        "document_id": d.id,
        "id": d.id,
        "source_type": d.source_type.value,
        "url_or_path": d.url_or_path,
        "language": d.language,
        "raw_text": d.raw_text,
        "created_at": d.created_at.isoformat(),
    }


def chunk_payload(c: Chunk):
    return {
        "chunk_id": c.id,
        "document_id": c.doc_id,
        "text": c.text,
        "order": c.order,
    }


@router.get("/documents/{document_id}")
def get_document(document_id: str, db: Session = Depends(get_db)):
    d = db.get(Document, document_id)
    if not d:
        raise HTTPException(status_code=404, detail="Document not found")
    return document_payload(d)


@router.get("/documents/{document_id}/chunks")
def list_document_chunks(document_id: str, db: Session = Depends(get_db)):
    d = db.get(Document, document_id)
    if not d:
        raise HTTPException(status_code=404, detail="Document not found")
    chunks = db.query(Chunk).filter(Chunk.doc_id == document_id).order_by(Chunk.order).all()
    return [chunk_payload(c) for c in chunks]
