import hashlib

from sqlalchemy import select

from celery_app import celery
from db import SessionLocal
from models import ArtifactReview, Chunk, Claim, Document, Job, SlidePack
from services import evidence, export as ex, ingestion as ing, rag

STAGES = ["ingest", "normalize", "embed", "analyze", "verify", "contradictions", "synthesize", "export", "review"]


def _stable_id(prefix, *parts):
    """Same content gives the same id, so citations survive a rerun."""
    return f"{prefix}_{hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest()[:16]}"


def _set_stage(s, job, stage, status):
    # Assign a new dict: SQLAlchemy does not notice changes made inside a JSONB value.
    job.stages = {**(job.stages or {}), stage: status}
    s.commit()


def _chunks(s, doc_id):
    return s.execute(select(Chunk).where(Chunk.doc_id == doc_id).order_by(Chunk.order)).scalars().all()


def pack_claims(s, pack):
    """Claims of an artifact's sources, each with its citation re-checked against the stored chunk."""
    order = [r["doc_id"] for r in pack.references or []]
    rows = s.execute(
        select(Claim, Chunk).join(Chunk, Claim.chunk_id == Chunk.id).where(Claim.doc_id.in_(order))
    ).all()
    rows.sort(key=lambda r: (order.index(r[0].doc_id), r[1].order, (r[0].support_span or {}).get("charRange", [0])[0]))
    out = []
    for cl, ch in rows:
        span = cl.support_span or {}
        start, end = span.get("charRange", [0, 0])
        quote = span.get("quote", "")
        out.append({
            "claim_id": cl.claim_id, "doc_id": cl.doc_id, "chunk_id": cl.chunk_id, "text": cl.text,
            "quote": quote, "strength": cl.strength, "support_type": cl.support_type,
            "support_span": span, "citation_key": cl.citation_key,
            "citation_verified": bool(quote) and ch.text[start:end] == quote,
        })
    return out


@celery.task(name="run_pipeline")
def run_pipeline(job_id: str, source_ids, export_options):
    s = SessionLocal()
    try:
        job = s.get(Job, job_id)
        if job:
            try:
                _run(s, job, source_ids, (export_options or {}).get("pack_id"))
            except Exception as exc:
                s.rollback()
                job = s.get(Job, job_id)
                job.status, job.error = "failed", str(exc)
                job.stages = {k: "failed" if v == "running" else v for k, v in (job.stages or {}).items()}
                s.commit()
                raise
    finally:
        s.close()


def _run(s, job, source_ids, pack_id):
    job.status = "running"
    _set_stage(s, job, "ingest", "running")
    found = {d.id: d for d in s.execute(select(Document).where(Document.id.in_(source_ids))).scalars()}
    docs = [found[i] for i in dict.fromkeys(source_ids) if i in found]
    for d in docs:
        d.raw_text, d.language, d.media = ing.ingest_by_type(d.source_type.value, d.url_or_path or "")
    notes = ing.source_notes(docs)
    _set_stage(s, job, "ingest", "completed")

    _set_stage(s, job, "normalize", "running")
    ids = [d.id for d in docs]
    # Claims point at chunks, so they have to go first.
    s.query(Claim).filter(Claim.doc_id.in_(ids)).delete(synchronize_session=False)
    s.query(Chunk).filter(Chunk.doc_id.in_(ids)).delete(synchronize_session=False)
    page_of = {}
    for d in docs:
        # Each page is chunked on its own, so a chunk and its claims lie on one page.
        parts = [(page, t) for page, text in ing.pages(d.source_type.value, d.raw_text) for t in rag.chunk_text(text)]
        for i, (page, text) in enumerate(parts):
            chunk_id = _stable_id("chk", d.id, i, text)
            page_of[chunk_id] = page
            s.add(Chunk(id=chunk_id, doc_id=d.id, text=text, order=i))
    _set_stage(s, job, "normalize", "completed")

    _set_stage(s, job, "embed", "running")
    for d in docs:
        chunks = _chunks(s, d.id)
        for c, v in zip(chunks, rag.embed_chunks([c.text for c in chunks])):
            c.embedding = v
    _set_stage(s, job, "embed", "completed")

    _set_stage(s, job, "analyze", "running")
    for d in docs:
        chunks = [{"chunk_id": c.id, "text": c.text} for c in _chunks(s, d.id)]
        seen = set()
        for cl in evidence.extract_claims(chunks):
            claim_id = _stable_id("clm", cl["chunk_id"], cl["span"], cl["text"])
            if claim_id in seen:
                continue
            seen.add(claim_id)
            page = page_of[cl["chunk_id"]]
            s.add(Claim(
                claim_id=claim_id, doc_id=d.id, chunk_id=cl["chunk_id"], text=cl["text"], support_type="quote",
                support_span={"charRange": cl["span"], "quote": cl["quote"], **({"page": page} if page else {})},
                strength=cl["strength"], citation_key=f"{d.id}:{cl['chunk_id']}" + (f", p. {page}" if page else ""),
            ))
    _set_stage(s, job, "analyze", "completed")

    _set_stage(s, job, "verify", "running")
    pack = s.get(SlidePack, pack_id) if pack_id else SlidePack(
        title="Research Ops Artifact", thesis="Traceable research claims and summaries.", exports={}
    )
    if pack is None:
        raise ValueError("Workspace no longer exists")
    if not pack_id:
        pack.references = [{"doc_id": d.id, "source_type": d.source_type.value, "url_or_path": d.url_or_path} for d in docs]
        s.add(pack)
        s.commit()
    claims = pack_claims(s, pack)
    if not all(c["citation_verified"] for c in claims):
        raise ValueError("A claim's quote does not match its source chunk")
    _set_stage(s, job, "verify", "completed")

    _set_stage(s, job, "contradictions", "running")
    contradictions = evidence.find_contradictions(
        [{"claim_id": c["claim_id"], "doc_id": c["doc_id"], "text": c["text"]} for c in claims]
    )
    _set_stage(s, job, "contradictions", "completed")

    _set_stage(s, job, "synthesize", "running")
    pack.sections = [{
        "title": f"{d.source_type.value.upper()} {d.id}",
        "bullets": [{"text": c["text"], "citation_key": c["citation_key"]} for c in claims if c["doc_id"] == d.id],
        "figures": [],
    } for d in docs]
    # New evidence always needs a new review.
    review = s.get(ArtifactReview, pack.pack_id) or ArtifactReview(pack_id=pack.pack_id)
    review.state, review.reviewer, review.note, review.decided_at = "pending", None, None, None
    review.claim_decisions, review.contradictions = {}, contradictions
    s.add(review)
    _set_stage(s, job, "synthesize", "completed")

    _set_stage(s, job, "export", "running")
    pack.exports = export_evidence(pack, claims, contradictions, notes)
    _set_stage(s, job, "export", "completed")
    job.stages = {**job.stages, "review": "waiting for a person"}
    job.status, job.result = "completed", {
        "pack_id": pack.pack_id, "exports": pack.exports, "source_notes": notes,
    }
    s.commit()


def _without_text(notes):
    return [n["document_id"] for n in notes if not n["has_text"]]


def export_evidence(pack, claims, contradictions, notes):
    """Files available before review. The slide-style ones are marked as drafts."""
    ex.remove_final(pack.pack_id)
    pid, title = pack.pack_id, f"DRAFT, evidence not reviewed: {pack.title}"
    slides = ex.save_marp_markdown(pid, title, pack.sections)
    paths = {
        "pptx": ex.render_pptx(pid, title, pack.sections),
        "pdf": ex.render_pdf_simple(pid, title, pack.sections),
        "html": ex.render_html_from_markdown(slides, pid),
        "md": ex.save_notes_md(pid, ["Evidence review required before final export."]),
        "json": ex.save_datapack_json(pid, {
            "pack_id": pid, "title": pack.title, "sections": pack.sections,
            "references": pack.references, "claims": claims,
        }),
        "literature_matrix": ex.save_literature_matrix(pid, claims),
        "contradictions": ex.save_contradictions_md(pid, contradictions, claims),
        "evidence_review": ex.save_evidence_review(pid, {
            "artifact_id": pid, "state": "pending", "claims": claims,
            "contradictions": contradictions, "sources_without_text": _without_text(notes), "source_notes": notes,
        }),
    }
    for path in paths.values():
        ex.upload_to_minio(path)
    return paths


def export_final(pack, review, claims, notes):
    """Files that exist only after a person approved the evidence."""
    pid = pack.pack_id
    approved = [c for c in claims if review.claim_decisions.get(c["claim_id"]) == "approved"]
    rejected = [c for c in claims if review.claim_decisions.get(c["claim_id"]) == "rejected"]
    kept = {c["claim_id"] for c in approved}
    open_items = [x for x in review.contradictions if x["claim_a"] in kept and x["claim_b"] in kept]
    info = {"reviewer": review.reviewer, "decided_at": review.decided_at.isoformat(timespec="seconds")}
    sections = []
    for doc_id in dict.fromkeys(c["doc_id"] for c in approved):
        sections.append({"title": doc_id, "bullets": [c for c in approved if c["doc_id"] == doc_id]})
    paths = {
        "evidence_review": ex.save_evidence_review(pid, {
            "artifact_id": pid, "state": review.state, **info, "note": review.note,
            "claims": [{**c, "decision": review.claim_decisions[c["claim_id"]]} for c in claims],
            "contradictions": review.contradictions,
            "sources_without_text": _without_text(notes), "source_notes": notes,
        }),
        "project_brief": ex.save_project_brief(pid, pack.title, pack.thesis, approved, open_items, info),
        "followups": ex.save_followups(pid, open_items, rejected, notes),
        "brief_deck": ex.render_pptx(pid, pack.title, sections, name="brief_deck"),
    }
    keep = [pack.exports["literature_matrix"], pack.exports["contradictions"]]
    paths["artifact_bundle"] = ex.save_bundle(pid, keep + list(paths.values()))
    for path in paths.values():
        ex.upload_to_minio(path)
    return paths
