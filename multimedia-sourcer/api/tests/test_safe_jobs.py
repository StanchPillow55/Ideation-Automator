"""A run that fails, is stopped, comes late or overlaps must not damage the evidence of its workspace."""
import json
import os

import pytest
from fastapi.testclient import TestClient

import tasks
from app import app
from db import SessionLocal, init_db
from models import Claim, Job, SlidePack
from services import evidence, export

c = TestClient(app)
A = b"The pilot program improved reaction time by 12 percent. Every participant finished the full program."
B = b"The pilot program did not improve reaction time overall. Costs stayed within the planned annual budget."
NEW = b"A new trial with forty people found no change in the error rate."


@pytest.fixture(autouse=True)
def _db():
    init_db()


def upload(wid, name, data):
    r = c.post(f"/v1/workspaces/{wid}/sources/upload", data={"source_type": "text"}, files={"file": (name, data)})
    assert r.status_code == 200, r.text
    return r.json()


def deliver(up, wid):
    """What the worker does with the message of this upload: its source list is the one from the time of the upload."""
    with SessionLocal() as s:
        ids = list(s.get(Job, up["job_id"]).source_ids)
    tasks.run_pipeline(up["job_id"], ids, {"pack_id": wid})
    return job(up)


def job(up):
    return c.get(f"/v1/jobs/{up['job_id']}").json()


def review(wid):
    return c.get(f"/v1/artifacts/{wid}/review").json()


def sources(wid):
    return {s["document_id"]: s["read"] for s in c.get(f"/v1/workspaces/{wid}/sources").json()}


def claim_ids(wid):
    return [x["claim_id"] for x in review(wid)["claims"]]


def approve(wid):
    c.post(f"/v1/artifacts/{wid}/review/claims", json={"decisions": {i: "approved" for i in claim_ids(wid)}})
    r = c.post(f"/v1/artifacts/{wid}/review", json={"decision": "approved", "reviewer": "Ada"})
    assert r.status_code == 200, r.text
    return r.json()


def brief(wid):
    return c.get(f"/exports/project_brief-{wid}.md")


def files(wid):
    return {n for n in os.listdir(os.environ["EXPORTS_DIR"]) if wid in n}


def linked(wid):
    return {os.path.basename(p) for p in c.get(f"/v1/artifacts/{wid}").json()["exports"].values()}


@pytest.fixture
def wid():
    """A workspace with two sources that were read, and evidence that waits for a review."""
    wid = c.post("/v1/workspaces", json={"title": "Pilot review"}).json()["workspace_id"]
    for name, data in (("a.txt", A), ("b.txt", B)):
        assert deliver(upload(wid, name, data), wid)["status"] == "completed"
    assert len(claim_ids(wid)) == 4
    return wid


def broken(*_, **__):
    raise ValueError("the model did not answer")


class Killed(BaseException):
    """Stands for a worker that is killed: nothing after it runs, no error handling either."""


def killed(*_, **__):
    raise Killed


STEPS = [
    (tasks.ing, "ingest_by_type"), (tasks.rag, "embed_chunks"), (evidence, "extract_claims"),
    (evidence, "find_contradictions"), (export, "save_literature_matrix"), (export, "upload_to_minio"),
]


@pytest.mark.parametrize("module, step", STEPS, ids=[name for _, name in STEPS])
def test_failed_run_keeps_the_old_evidence_and_withdraws_the_approval(wid, monkeypatch, module, step):
    approve(wid)
    before, drafts = claim_ids(wid), files(wid)
    up = upload(wid, "new.txt", NEW)
    with SessionLocal() as s:  # approved again while the run was still waiting
        s.get(tasks.ArtifactReview, wid).state = "approved"
        s.commit()
    monkeypatch.setattr(module, step, broken)
    with pytest.raises(ValueError):
        deliver(up, wid)
    r = review(wid)
    assert job(up)["status"] == "failed" and "did not answer" in job(up)["error"]
    assert claim_ids(wid) == before and all(x["citation_verified"] for x in r["claims"])
    assert r["state"] == "pending" and r["reviewer"] is None and brief(wid).status_code == 404
    assert files(wid) == linked(wid) and files(wid) < drafts
    assert json.load(open(r["exports"]["evidence_review"]))["state"] == "pending"


def test_failure_in_the_middle_of_the_swap_undoes_all_of_it(wid, monkeypatch):
    """The last step has already deleted the old claims when this goes wrong."""
    before, up = claim_ids(wid), upload(wid, "new.txt", NEW)
    monkeypatch.setattr(tasks, "withdraw", broken)
    with pytest.raises(ValueError):
        deliver(up, wid)
    assert job(up)["status"] == "failed" and claim_ids(wid) == before and files(wid) == linked(wid)


def test_killed_worker_leaves_the_old_evidence_and_the_next_start_reports_it(wid, monkeypatch):
    before = claim_ids(wid)
    up = upload(wid, "new.txt", NEW)
    with monkeypatch.context() as m:
        m.setattr(evidence, "find_contradictions", killed)
        with pytest.raises(Killed):
            deliver(up, wid)
    assert job(up)["status"] == "running" and claim_ids(wid) == before
    approve(wid)
    tasks._before_the_first_job()
    j = job(up)
    assert j["status"] == "failed" and "worker was stopped" in j["error"] and "running" not in j["stages"].values()
    assert claim_ids(wid) == before and review(wid)["state"] == "pending" and brief(wid).status_code == 404


def test_waiting_jobs_are_sent_again_after_a_stop_and_run_once(wid, monkeypatch):
    up = upload(wid, "new.txt", NEW)
    with SessionLocal() as s:
        s.add(Job(job_id="job_older", source_ids=["doc_x"], status="queued", result={}))
        s.commit()
    sent = []
    monkeypatch.setattr(tasks.run_pipeline, "delay", lambda *a: sent.append(a))
    tasks.recover_jobs()
    [message] = [m for m in sent if m[0] == up["job_id"]]
    assert "job_older" not in [m[0] for m in sent]  # nobody knows its workspace, so it is left alone
    tasks.run_pipeline(*message)
    assert job(up)["status"] == "completed" and all(sources(wid).values())
    approve(wid)
    tasks.run_pipeline(*message)  # the queue delivers the first message as well, an hour later
    assert review(wid)["state"] == "approved" and brief(wid).status_code == 200


def test_recovery_problem_does_not_stop_the_worker(monkeypatch):
    monkeypatch.setattr(tasks, "recover_jobs", broken)
    tasks._before_the_first_job()


def test_upload_withdraws_the_approval_at_once(wid):
    approve(wid)
    assert brief(wid).status_code == 200
    up = upload(wid, "new.txt", NEW)
    r = review(wid)
    assert r["state"] == "pending" and brief(wid).status_code == 404 and "project_brief" not in r["exports"]
    assert files(wid) == linked(wid)
    assert {x["decision"] for x in r["claims"]} == {"approved"}  # the decisions on the old claims are kept
    deliver(up, wid)
    assert {x["decision"] for x in review(wid)["claims"]} == {"pending"}


def test_late_job_with_an_older_source_list_is_skipped(wid):
    first, second = upload(wid, "c.txt", NEW), upload(wid, "d.txt", b"The last source has one plain sentence.")
    assert deliver(second, wid)["status"] == "completed"
    approve(wid)
    before, stored = claim_ids(wid), files(wid)
    late = deliver(first, wid)
    assert late["status"] == "skipped" and late["error"] is None and set(late["stages"].values()) == {"skipped"}
    assert claim_ids(wid) == before and files(wid) == stored and all(sources(wid).values())
    assert review(wid)["state"] == "approved" and brief(wid).status_code == 200


def test_source_added_during_a_run_is_left_to_its_own_run(wid, monkeypatch):
    before, first, later = claim_ids(wid), upload(wid, "c.txt", NEW), {}
    find = evidence.find_contradictions

    def slow(claims):
        later["up"] = upload(wid, "d.txt", b"The last source has one plain sentence.")
        return find(claims)

    monkeypatch.setattr(evidence, "find_contradictions", slow)
    assert deliver(first, wid)["status"] == "skipped"
    monkeypatch.setattr(evidence, "find_contradictions", find)
    assert claim_ids(wid) == before and files(wid) == linked(wid)
    assert list(sources(wid).values()) == [True, True, False, False]
    assert deliver(later["up"], wid)["status"] == "completed"
    assert len(claim_ids(wid)) == 6 and all(sources(wid).values())


def test_unfinished_source_is_named_on_the_page_and_in_the_brief(wid, monkeypatch):
    up = upload(wid, "new.txt", NEW)
    with monkeypatch.context() as m:
        m.setattr(evidence, "extract_claims", broken)
        with pytest.raises(ValueError):
            deliver(up, wid)
    doc = up["document_id"]
    [note] = review(wid)["source_notes"]
    assert note["document_id"] == doc and note["unfinished"] and "new.txt" in note["source"]
    assert [i for i, read in sources(wid).items() if not read] == [doc]
    ex = approve(wid)["exports"]
    text = brief(wid).text
    assert "## Sources this brief does not cover" in text and doc in text.split("does not cover")[1]
    assert {"type": "read_source", "document_id": doc, "question": note["note"]} in json.load(open(ex["followups"]))
    assert json.load(open(ex["evidence_review"]))["sources_without_text"] == [doc]
    # The next upload brings it back.
    assert deliver(upload(wid, "e.txt", b"One more plain sentence is here."), wid)["status"] == "completed"
    assert review(wid)["source_notes"] == [] and all(sources(wid).values()) and len(claim_ids(wid)) == 6
    approve(wid)
    assert "does not cover" not in brief(wid).text


def test_first_run_that_fails_still_shows_which_source_was_not_read(monkeypatch):
    wid = c.post("/v1/workspaces", json={}).json()["workspace_id"]
    up = upload(wid, "a.txt", A)
    monkeypatch.setattr(evidence, "extract_claims", broken)
    with pytest.raises(ValueError):
        deliver(up, wid)
    assert sources(wid) == {up["document_id"]: False} and files(wid) == set()
    assert c.get(f"/v1/artifacts/{wid}/review").status_code == 404


def test_sources_from_before_this_was_recorded_count_as_read(wid):
    with SessionLocal() as s:
        p = s.get(SlidePack, wid)
        p.references = [{k: v for k, v in r.items() if k != "read"} for r in p.references]
        s.commit()
    assert review(wid)["source_notes"] == [] and all(sources(wid).values())


def test_each_run_writes_its_own_files_and_removes_the_old_ones(wid):
    old = linked(wid)
    up = upload(wid, "c.txt", NEW)
    deliver(up, wid)
    assert not old & linked(wid) and files(wid) == linked(wid)
    assert all(up["job_id"] in name for name in files(wid))


def test_approval_from_before_files_had_the_job_in_their_name(wid):
    """The approved evidence review then had the name of the draft, so it cannot stay when the approval is withdrawn."""
    approve(wid)
    folder = os.environ["EXPORTS_DIR"]
    with SessionLocal() as s:
        p = s.get(SlidePack, wid)
        os.rename(p.exports["literature_matrix"], f"{folder}/literature_matrix-{wid}.csv")
        p.exports = {**p.exports, "literature_matrix": f"{folder}/literature_matrix-{wid}.csv"}
        s.commit()
    upload(wid, "c.txt", NEW)
    assert "evidence_review" not in review(wid)["exports"] and f"evidence_review-{wid}.json" not in files(wid)


def test_unreachable_object_storage_does_not_undo_a_finished_run(wid, monkeypatch):
    approve(wid)
    monkeypatch.setattr(export, "delete_from_minio", broken)
    up = upload(wid, "c.txt", NEW)
    assert brief(wid).status_code == 404
    assert deliver(up, wid)["status"] == "completed" and len(claim_ids(wid)) == 5


def test_failed_run_from_the_jobs_page_leaves_no_empty_workspace(wid, monkeypatch):
    count = lambda: len(c.get("/v1/workspaces").json())
    before, claims = count(), claim_ids(wid)
    ids = list(sources(wid))
    j = c.post("/v1/pipelines/run", json={"source_ids": ids}).json()
    monkeypatch.setattr(evidence, "find_contradictions", broken)
    with pytest.raises(ValueError):
        tasks.run_pipeline(j["job_id"], ids, {})
    assert job(j)["status"] == "failed" and count() == before and claim_ids(wid) == claims


def test_claims_are_stored_once(wid):
    with SessionLocal() as s:
        stored = s.query(Claim).filter(Claim.doc_id.in_(list(sources(wid)))).count()
    assert stored == len(claim_ids(wid)) == 4
