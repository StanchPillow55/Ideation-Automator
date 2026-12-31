import hashlib
import logging
import os
from types import SimpleNamespace

from celery.signals import worker_init
from sqlalchemy import select

from celery_app import celery
from db import SessionLocal, engine
from models import ArtifactReview, Chunk, Claim, Document, Job, SlidePack, gen_id
from services import evidence, export as ex, ingestion as ing, rag

log = logging.getLogger(__name__)
# Links that exist only while the evidence is approved.
FINAL = ("project_brief", "followups", "brief_deck", "artifact_bundle")
STAGES = ["ingest", "normalize", "embed", "analyze", "verify", "contradictions", "synthesize", "export", "review"]


def _stable_id(prefix, *parts):
    """Same content gives the same id, so citations survive a rerun."""
    return f"{prefix}_{hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest()[:16]}"


def _set_stage(s, job, stage, status):
    # Assign a new dict: SQLAlchemy does not notice changes made inside a JSONB value.
    job.stages = {**(job.stages or {}), stage: status}
    s.commit()


def _claim(cl, ch):
    """One claim with its citation re-checked against the chunk it came from."""
    span = cl.support_span or {}
    start, end = span.get("charRange", [0, 0])
    quote = span.get("quote", "")
    return {
        "claim_id": cl.claim_id, "doc_id": cl.doc_id, "chunk_id": cl.chunk_id, "text": cl.text,
        "quote": quote, "strength": cl.strength, "support_type": cl.support_type,
        "support_span": span, "citation_key": cl.citation_key,
        "citation_verified": bool(quote) and ch.text[start:end] == quote,
    }


def _in_order(rows, order):
    rows = sorted(rows, key=lambda r: (order.index(r[0].doc_id), r[1].order, (r[0].support_span or {}).get("charRange", [0])[0]))
    return [_claim(cl, ch) for cl, ch in rows]


def pack_claims(s, pack):
    """Claims of an artifact's sources, as stored by the last run that finished."""
    order = _ids(pack)
    rows = s.execute(
        select(Claim, Chunk).join(Chunk, Claim.chunk_id == Chunk.id).where(Claim.doc_id.in_(order))
    ).all()
    return _in_order(rows, order)


def _ids(pack):
    return [r["doc_id"] for r in pack.references or []]


def pack_notes(s, pack):
    """What a reviewer must know: sources that no run has finished, and sources without their whole text."""
    docs = {d.id: d for d in s.execute(select(Document).where(Document.id.in_(_ids(pack)))).scalars()}
    # Sources added before "read" was recorded do not have it, and count as read.
    waiting = [r["doc_id"] for r in pack.references or [] if r.get("read") is False]
    return [{
        "document_id": i, "source": os.path.basename(docs[i].url_or_path or ""), "has_text": False, "unfinished": True,
        "note": "No run has finished reading this source, so its claims are missing here. If no run is going, add "
                "another file to this workspace to have it read.",
    } for i in waiting if i in docs] + ing.source_notes([docs[i] for i in _ids(pack) if i in docs])


def withdraw(pack, review):
    """Take an approval back: the decision, the links to the final files, and the files on this machine."""
    review.state, review.reviewer, review.note, review.decided_at = "pending", None, None, None
    if any(k in (pack.exports or {}) for k in FINAL):
        kept = {k: v for k, v in pack.exports.items() if k not in FINAL}
        kept.pop("evidence_review", None)  # the approved one; the draft lies next to the other drafts
        draft = ex.draft_review(kept.get("literature_matrix"), pack.pack_id)
        pack.exports = {**kept, **({"evidence_review": draft} if draft else {})}
        ex.remove_final(pack.pack_id)


def _quietly(what, *args):
    """Clean up without failing: these files are no longer linked from anywhere."""
    try:
        what(*args)
    except Exception:
        log.warning("Could not remove old files", exc_info=True)


def remove_copies(pack_id):
    """Remove the withdrawn files from object storage as well, if it can be reached."""
    _quietly(ex.remove_final_copies, pack_id)


def _fail(s, job_id, message):
    """Mark a run as failed. The old evidence stays, but an approval does not outlive a failed run."""
    s.rollback()
    job = s.get(Job, job_id)
    job.status, job.error = "failed", message
    job.stages = {k: "failed" if v == "running" else v for k, v in (job.stages or {}).items()}
    pack_id = (job.result or {}).get("pack_id")
    pack = s.get(SlidePack, pack_id, with_for_update=True) if pack_id else None
    review = s.get(ArtifactReview, pack_id, with_for_update=True) if pack else None
    if review and review.state == "approved":
        withdraw(pack, review)
    s.commit()
    if review:
        remove_copies(pack_id)


@celery.task(name="run_pipeline")
def run_pipeline(job_id: str, source_ids, export_options):
    s = SessionLocal()
    try:
        # Only one run can take a job, and only once: the queue can deliver a job again an hour later.
        taken = s.query(Job).filter(Job.job_id == job_id, Job.status == "queued").update({"status": "running"})
        s.commit()
        if taken:
            try:
                _run(s, s.get(Job, job_id), source_ids, (export_options or {}).get("pack_id"))
            except Exception as exc:
                _fail(s, job_id, str(exc))
                raise
    finally:
        s.close()


def recover_jobs():
    """After a stop: a job that says "running" has no worker any more, and a waiting one is sent again."""
    s = SessionLocal()
    try:
        for job_id in s.execute(select(Job.job_id).where(Job.status == "running")).scalars().all():
            _fail(s, job_id, "The worker was stopped during this run. Add another file to the workspace to run it again.")
        for job in s.execute(select(Job).where(Job.status == "queued").order_by(Job.created_at)).scalars().all():
            if "pack_id" in (job.result or {}):  # older jobs do not say which workspace they belong to
                run_pipeline.delay(job.job_id, job.source_ids, {"pack_id": job.result["pack_id"]})
    finally:
        s.close()


@worker_init.connect
def _before_the_first_job(**_):
    try:
        recover_jobs()
    except Exception:
        log.warning("Could not look for jobs of a stopped worker", exc_info=True)
    finally:
        engine.dispose()  # the worker's child processes must not share this connection


def _skip(s, job):
    """A newer upload has its own run, which reads these sources too."""
    s.rollback()
    job.status, job.stages = "skipped", {k: v if v == "completed" else "skipped" for k, v in (job.stages or {}).items()}
    s.commit()


def _run(s, job, source_ids, pack_id):
    # Nothing that a reviewer can see changes before the last step, so a run that fails or is stopped leaves the old
    # evidence as it was.
    source_ids = list(dict.fromkeys(source_ids))
    if pack_id:
        pack = s.get(SlidePack, pack_id)
        if pack is None:
            raise ValueError("Workspace no longer exists")
        if _ids(pack) != source_ids:
            return _skip(s, job)
        title = pack.title
    else:
        pack, title = None, "Research Ops Artifact"
    pid = pack_id or gen_id("pack")

    _set_stage(s, job, "ingest", "running")
    found = {d.id: d for d in s.execute(select(Document).where(Document.id.in_(source_ids))).scalars()}
    docs = [SimpleNamespace(id=i, kind=found[i].source_type.value, url_or_path=found[i].url_or_path) for i in source_ids if i in found]
    for d in docs:
        d.raw_text, d.language, d.media = ing.ingest_by_type(d.kind, d.url_or_path or "")
    notes = ing.source_notes(docs)
    _set_stage(s, job, "ingest", "completed")

    _set_stage(s, job, "normalize", "running")
    chunks, page_of = {}, {}
    for d in docs:
        # Each page is chunked on its own, so a chunk and its claims lie on one page.
        parts = [(page, t) for page, text in ing.pages(d.kind, d.raw_text) for t in rag.chunk_text(text)]
        for i, (page, text) in enumerate(parts):
            chunk_id = _stable_id("chk", d.id, i, text)
            page_of[chunk_id] = page
            chunks[chunk_id] = Chunk(id=chunk_id, doc_id=d.id, text=text, order=i)
    _set_stage(s, job, "normalize", "completed")

    _set_stage(s, job, "embed", "running")
    for d in docs:
        own = [c for c in chunks.values() if c.doc_id == d.id]
        for c, v in zip(own, rag.embed_chunks([c.text for c in own])):
            c.embedding = v
    _set_stage(s, job, "embed", "completed")

    _set_stage(s, job, "analyze", "running")
    new = {}
    for d in docs:
        for cl in evidence.extract_claims([{"chunk_id": c.id, "text": c.text} for c in chunks.values() if c.doc_id == d.id]):
            claim_id = _stable_id("clm", cl["chunk_id"], cl["span"], cl["text"])
            page = page_of[cl["chunk_id"]]
            new[claim_id] = Claim(
                claim_id=claim_id, doc_id=d.id, chunk_id=cl["chunk_id"], text=cl["text"], support_type="quote",
                support_span={"charRange": cl["span"], "quote": cl["quote"], **({"page": page} if page else {})},
                strength=cl["strength"], citation_key=f"{d.id}:{cl['chunk_id']}" + (f", p. {page}" if page else ""),
            )
    _set_stage(s, job, "analyze", "completed")

    _set_stage(s, job, "verify", "running")
    claims = _in_order([(cl, chunks[cl.chunk_id]) for cl in new.values()], [d.id for d in docs])
    if not all(c["citation_verified"] for c in claims):
        raise ValueError("A claim's quote does not match its source chunk")
    _set_stage(s, job, "verify", "completed")

    _set_stage(s, job, "contradictions", "running")
    contradictions = evidence.find_contradictions(
        [{"claim_id": c["claim_id"], "doc_id": c["doc_id"], "text": c["text"]} for c in claims]
    )
    _set_stage(s, job, "contradictions", "completed")

    _set_stage(s, job, "synthesize", "running")
    sections = [{
        "title": f"{d.kind.upper()} {d.id}",
        "bullets": [{"text": c["text"], "citation_key": c["citation_key"]} for c in claims if c["doc_id"] == d.id],
        "figures": [],
    } for d in docs]
    references = [{"doc_id": d.id, "source_type": d.kind, "url_or_path": d.url_or_path, "read": True} for d in docs]
    _set_stage(s, job, "synthesize", "completed")

    _set_stage(s, job, "export", "running")
    exports = {}
    try:
        export_evidence(exports, pid, job.job_id, title, sections, references, claims, contradictions, notes)
        old = _replace(s, job, pack, pid, docs, chunks, new, sections, references, contradictions, exports, notes)
    except Exception:
        _quietly(ex.remove, list(exports.values()))
        raise
    if old is None:
        _quietly(ex.remove, list(exports.values()))
        return _skip(s, job)
    _quietly(ex.remove, [path for path in old.values() if path not in exports.values()])
    remove_copies(pid)


def _replace(s, job, pack, pid, docs, chunks, claims, sections, references, contradictions, exports, notes):
    """Swap the old evidence for the new in one transaction. Returns the old files, or None if a source was added meanwhile."""
    ids = [d.id for d in docs]
    if pack is None:
        pack = SlidePack(pack_id=pid, title="Research Ops Artifact", thesis="Traceable research claims and summaries.", exports={})
        s.add(pack)
        s.flush()
    else:
        # The same lock as an upload and a review, so neither can come in between.
        pack = s.get(SlidePack, pid, with_for_update=True, populate_existing=True)
        if _ids(pack) != ids:
            return None
    # Claims point at chunks, so they have to go first.
    s.query(Claim).filter(Claim.doc_id.in_(ids)).delete(synchronize_session=False)
    s.query(Chunk).filter(Chunk.doc_id.in_(ids)).delete(synchronize_session=False)
    for d in docs:
        row = s.get(Document, d.id)
        row.raw_text, row.language, row.media = d.raw_text, d.language, d.media
    s.add_all(chunks.values())
    s.flush()
    s.add_all(claims.values())
    # New evidence always needs a new review.
    review = s.get(ArtifactReview, pid, with_for_update=True, populate_existing=True) or ArtifactReview(pack_id=pid)
    old = dict(pack.exports or {})
    withdraw(pack, review)
    review.claim_decisions, review.contradictions = {}, contradictions
    s.add(review)
    pack.sections, pack.references, pack.exports = sections, references, exports
    job.stages = {**job.stages, "export": "completed", "review": "waiting for a person"}
    job.status, job.result = "completed", {"pack_id": pid, "exports": exports, "source_notes": notes}
    s.commit()
    return {k: v for k, v in old.items() if k not in FINAL}


def _without_text(notes):
    return [n["document_id"] for n in notes if not n["has_text"]]


def export_evidence(paths, pid, job_id, title, sections, references, claims, contradictions, notes):
    """Files available before review, added to `paths` one by one. The slide-style ones are marked as drafts.

    Their names hold the job, so two runs of one workspace never write the same file.
    """
    tag, draft = f"{pid}-{job_id}", f"DRAFT, evidence not reviewed: {title}"
    slides = ex.save_marp_markdown(tag, draft, sections)
    try:
        paths["html"] = ex.render_html_from_markdown(slides, tag)
    finally:
        os.remove(slides)
    paths["pptx"] = ex.render_pptx(tag, draft, sections)
    paths["pdf"] = ex.render_pdf_simple(tag, draft, sections)
    paths["md"] = ex.save_notes_md(tag, ["Evidence review required before final export."])
    paths["json"] = ex.save_datapack_json(tag, {
        "pack_id": pid, "title": title, "sections": sections, "references": references, "claims": claims,
    })
    paths["literature_matrix"] = ex.save_literature_matrix(tag, claims)
    paths["contradictions"] = ex.save_contradictions_md(tag, contradictions, claims)
    paths["evidence_review"] = ex.save_evidence_review(tag, {
        "artifact_id": pid, "state": "pending", "claims": claims,
        "contradictions": contradictions, "sources_without_text": _without_text(notes), "source_notes": notes,
    })
    for path in paths.values():
        ex.upload_to_minio(path)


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
        "project_brief": ex.save_project_brief(pid, pack.title, pack.thesis, approved, open_items, info, [n for n in notes if n.get("unfinished")]),
        "followups": ex.save_followups(pid, open_items, rejected, notes),
        "brief_deck": ex.render_pptx(pid, pack.title, sections, name="brief_deck"),
    }
    keep = [pack.exports["literature_matrix"], pack.exports["contradictions"]]
    paths["artifact_bundle"] = ex.save_bundle(pid, keep + list(paths.values()))
    for path in paths.values():
        ex.upload_to_minio(path)
    return paths
