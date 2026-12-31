from datetime import datetime
from typing import Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from models import ArtifactReview, Document, SlidePack
from routers.claims import get_db
from services import ingestion
from tasks import export_evidence, export_final, pack_claims

router = APIRouter()
FINAL = ("project_brief", "followups", "brief_deck", "artifact_bundle")


class ClaimDecisions(BaseModel):
    decisions: Dict[str, Literal["approved", "rejected"]] = Field(min_length=1)


class ReviewDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewer: str = Field(min_length=1)
    note: Optional[str] = None


def _load(artifact_id: str, db: Session, lock: bool = False):
    p = db.get(SlidePack, artifact_id)
    review = db.get(ArtifactReview, artifact_id, with_for_update=lock)
    if not p or not review:
        raise HTTPException(status_code=404, detail="No evidence to review yet; run the pipeline first")
    return p, review, pack_claims(db, p)


def _payload(p, review, claims, notes):
    return {
        "artifact_id": p.pack_id,
        "state": review.state,
        "reviewer": review.reviewer,
        "note": review.note,
        "decided_at": review.decided_at.isoformat() if review.decided_at else None,
        "claims": [{**c, "decision": review.claim_decisions.get(c["claim_id"], "pending")} for c in claims],
        "contradictions": review.contradictions,
        "source_notes": notes,
        "exports": p.exports,
    }


def _reopen(p, review, claims, notes):
    """A changed decision withdraws an earlier approval and its final files."""
    review.state, review.reviewer, review.note, review.decided_at = "pending", None, None, None
    if any(k in p.exports for k in FINAL):
        p.exports = export_evidence(p, claims, review.contradictions, notes)


def _notes(p, db: Session):
    docs = db.query(Document).filter(Document.id.in_([r["doc_id"] for r in p.references])).order_by(Document.created_at).all()
    return ingestion.source_notes(docs)


@router.get("/artifacts/{artifact_id}/review")
def get_review(artifact_id: str, db: Session = Depends(get_db)):
    p, review, claims = _load(artifact_id, db)
    return _payload(p, review, claims, _notes(p, db))


@router.post("/artifacts/{artifact_id}/review/claims")
def decide_claims(artifact_id: str, req: ClaimDecisions, db: Session = Depends(get_db)):
    p, review, claims = _load(artifact_id, db, lock=True)
    unknown = set(req.decisions) - {c["claim_id"] for c in claims}
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown claims: {sorted(unknown)}")
    notes = _notes(p, db)
    _reopen(p, review, claims, notes)
    review.claim_decisions = {**review.claim_decisions, **req.decisions}
    db.commit()
    return _payload(p, review, claims, notes)


@router.post("/artifacts/{artifact_id}/review")
def decide(artifact_id: str, req: ReviewDecision, db: Session = Depends(get_db)):
    p, review, claims = _load(artifact_id, db, lock=True)
    if req.decision == "approved":
        states = [review.claim_decisions.get(c["claim_id"], "pending") for c in claims]
        if "pending" in states:
            raise HTTPException(status_code=409, detail=f"{states.count('pending')} claims still need a decision")
        if "approved" not in states:
            raise HTTPException(status_code=409, detail="No claim is approved, so there is nothing to brief")
        if not all(c["citation_verified"] for c in claims):
            raise HTTPException(status_code=409, detail="A citation no longer matches its source; run the pipeline again")
    notes = _notes(p, db)
    _reopen(p, review, claims, notes)
    review.state, review.reviewer, review.note = req.decision, req.reviewer, req.note
    review.decided_at = datetime.utcnow()
    if req.decision == "approved":
        p.exports = {**p.exports, **export_final(p, review, claims, notes)}
    db.commit()
    return _payload(p, review, claims, notes)
