from datetime import datetime
from typing import Dict, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from models import ArtifactReview, SlidePack
from routers.claims import get_db
from tasks import FINAL, export_final, pack_claims, pack_notes, remove_copies, withdraw

router = APIRouter()


class ClaimDecisions(BaseModel):
    decisions: Dict[str, Literal["approved", "rejected"]] = Field(min_length=1)


class ReviewDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewer: str = Field(min_length=1)
    note: Optional[str] = None


def _load(artifact_id: str, db: Session, lock: bool = False):
    # The workspace first, then its review: every place that locks both does it in this order.
    p = db.get(SlidePack, artifact_id, with_for_update=lock)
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


def _reopen(p, review):
    """A changed decision withdraws an earlier approval and its final files."""
    had_final = any(k in p.exports for k in FINAL)
    withdraw(p, review)
    if had_final:
        remove_copies(p.pack_id)


@router.get("/artifacts/{artifact_id}/review")
def get_review(artifact_id: str, db: Session = Depends(get_db)):
    p, review, claims = _load(artifact_id, db)
    return _payload(p, review, claims, pack_notes(db, p))


@router.post("/artifacts/{artifact_id}/review/claims")
def decide_claims(artifact_id: str, req: ClaimDecisions, db: Session = Depends(get_db)):
    p, review, claims = _load(artifact_id, db, lock=True)
    unknown = set(req.decisions) - {c["claim_id"] for c in claims}
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown claims: {sorted(unknown)}")
    notes = pack_notes(db, p)
    _reopen(p, review)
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
    notes = pack_notes(db, p)
    _reopen(p, review)
    review.state, review.reviewer, review.note = req.decision, req.reviewer, req.note
    review.decided_at = datetime.utcnow()
    if req.decision == "approved":
        p.exports = {**p.exports, **export_final(p, review, claims, notes)}
    db.commit()
    return _payload(p, review, claims, notes)
