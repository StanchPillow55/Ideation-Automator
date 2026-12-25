from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from db import SessionLocal
from models import Chunk, Claim, Document

router = APIRouter()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def claim_payload(cl: Claim):
    return {
        "claim_id": cl.claim_id,
        "document_id": cl.doc_id,
        "doc_id": cl.doc_id,
        "chunk_id": cl.chunk_id,
        "text": cl.text,
        "support_type": cl.support_type,
        "support_span": cl.support_span,
        "strength": cl.strength,
        "topics": cl.topics,
        "entities": cl.entities,
        "citation_key": cl.citation_key,
    }


def document_payload(d: Document):
    if not d:
        return None
    return {
        "document_id": d.id,
        "id": d.id,
        "source_type": d.source_type.value,
        "url_or_path": d.url_or_path,
        "language": d.language,
        "created_at": d.created_at.isoformat(),
    }


def chunk_payload(c: Chunk):
    if not c:
        return None
    return {
        "chunk_id": c.id,
        "document_id": c.doc_id,
        "text": c.text,
        "order": c.order,
    }


def evidence_snippet(cl: Claim, c: Chunk):
    if not c:
        return None
    span = cl.support_span or {}
    char_range = span.get("charRange") if isinstance(span, dict) else None
    if isinstance(char_range, list) and len(char_range) == 2:
        start = max(int(char_range[0]), 0)
        end = max(int(char_range[1]), start)
        return c.text[start:end]
    return c.text[:200]


@router.get("/claims/{claim_id}")
def get_claim(claim_id: str, db: Session = Depends(get_db)):
    cl = db.get(Claim, claim_id)
    if not cl:
        raise HTTPException(status_code=404, detail="Claim not found")
    return claim_payload(cl)


@router.get("/claims/{claim_id}/evidence")
def get_claim_evidence(claim_id: str, db: Session = Depends(get_db)):
    cl = db.get(Claim, claim_id)
    if not cl:
        raise HTTPException(status_code=404, detail="Claim not found")
    d = db.get(Document, cl.doc_id)
    c = db.get(Chunk, cl.chunk_id) if cl.chunk_id else None
    return {
        "claim_id": cl.claim_id,
        "claim_text": cl.text,
        "citation_key": cl.citation_key,
        "support_type": cl.support_type,
        "support_span": cl.support_span,
        "strength": cl.strength,
        "evidence_snippet": evidence_snippet(cl, c),
        "document": document_payload(d),
        "chunk": chunk_payload(c),
    }
