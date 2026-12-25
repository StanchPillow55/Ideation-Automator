import csv
import json
import os
import re
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import app
from db import init_db
from services import evidence, rag
from tasks import run_pipeline

c = TestClient(app)
ROOT = Path(__file__).resolve().parents[2]
A = b"The pilot program improved reaction time by 12 percent. Every participant finished the full program."
B = b"The pilot program did not improve reaction time overall. Costs stayed within the planned annual budget."


@pytest.fixture(autouse=True)
def _db():
    init_db()


def upload(wid, name, data, kind="text"):
    r = c.post(f"/v1/workspaces/{wid}/sources/upload", data={"source_type": kind}, files={"file": (name, data)})
    assert r.status_code == 200, r.text
    return r.json()


def run(job_id, wid):
    refs = [s["document_id"] for s in c.get(f"/v1/workspaces/{wid}/sources").json()]
    run_pipeline(job_id, refs, {"pack_id": wid})
    return c.get(f"/v1/jobs/{job_id}").json()


@pytest.fixture
def workspace():
    wid = c.post("/v1/workspaces", json={"title": "Pilot review"}).json()["workspace_id"]
    upload(wid, "a.txt", A)
    job = upload(wid, "b.txt", B)["job_id"]
    result = run(job, wid)
    assert result["status"] == "completed", result
    return wid


def approve_all(wid, reviewer="Reviewer"):
    claims = c.get(f"/v1/artifacts/{wid}/review").json()["claims"]
    c.post(f"/v1/artifacts/{wid}/review/claims", json={"decisions": {x["claim_id"]: "approved" for x in claims}})
    return c.post(f"/v1/artifacts/{wid}/review", json={"decision": "approved", "reviewer": reviewer})


def test_pipeline_fills_the_workspace_and_records_stages(workspace):
    w = c.get(f"/v1/workspaces/{workspace}").json()
    assert len(w["sections"]) == 2 and all(s["bullets"] for s in w["sections"])
    job = upload(workspace, "c.txt", b"A third source adds one more plain sentence.")["job_id"]
    stages = run(job, workspace)["stages"]
    assert stages.pop("review") == "waiting for a person"
    assert set(stages.values()) == {"completed"}
    assert len(c.get(f"/v1/workspaces/{workspace}").json()["sections"]) == 3


def test_every_claim_is_quoted_from_its_chunk(workspace):
    review = c.get(f"/v1/artifacts/{workspace}/review").json()
    assert len(review["claims"]) == 4
    for cl in review["claims"]:
        snippet = c.get(f"/v1/claims/{cl['claim_id']}/evidence").json()["evidence_snippet"]
        assert snippet == cl["quote"] and cl["citation_verified"]


def test_evidence_files_exist_before_review_but_not_the_brief(workspace):
    ex = c.get(f"/v1/artifacts/{workspace}").json()["exports"]
    assert "project_brief" not in ex and "artifact_bundle" not in ex
    assert len(list(csv.DictReader(open(ex["literature_matrix"])))) == 4
    assert "only one of the two is negated" in open(ex["contradictions"]).read()
    assert json.load(open(ex["evidence_review"]))["state"] == "pending"
    assert "DRAFT" in open(ex["html"]).read()


def test_brief_needs_a_decision_on_every_claim(workspace):
    r = c.post(f"/v1/artifacts/{workspace}/review", json={"decision": "approved", "reviewer": "R"})
    assert r.status_code == 409 and "4 claims" in r.json()["detail"]
    assert c.get(f"/exports/project_brief-{workspace}.md").status_code == 404


def test_approval_writes_brief_from_approved_claims_only(workspace):
    claims = c.get(f"/v1/artifacts/{workspace}/review").json()["claims"]
    decisions = {x["claim_id"]: "approved" for x in claims}
    dropped = next(x for x in claims if "budget" in x["text"])
    decisions[dropped["claim_id"]] = "rejected"
    c.post(f"/v1/artifacts/{workspace}/review/claims", json={"decisions": decisions})
    r = c.post(f"/v1/artifacts/{workspace}/review", json={"decision": "approved", "reviewer": "Ada"})
    assert r.status_code == 200, r.text
    brief = c.get(f"/exports/project_brief-{workspace}.md").text
    assert "approved by Ada" in brief and "12 percent" in brief and "budget" not in brief
    ex = r.json()["exports"]
    kinds = {i["type"] for i in json.load(open(ex["followups"]))}
    assert kinds == {"resolve_contradiction", "replace_rejected_claim"}
    assert set(zipfile.ZipFile(ex["artifact_bundle"]).namelist()) == {
        "literature_matrix.csv", "contradictions.md", "evidence_review.json",
        "project_brief.md", "followups.json", "brief_deck.pptx",
    }


def test_changed_decision_and_rerun_withdraw_the_brief(workspace):
    url = f"/exports/project_brief-{workspace}.md"
    first = approve_all(workspace).json()["claims"][0]["claim_id"]
    assert c.get(url).status_code == 200
    r = c.post(f"/v1/artifacts/{workspace}/review/claims", json={"decisions": {first: "rejected"}}).json()
    assert r["state"] == "pending" and "project_brief" not in r["exports"]
    assert c.get(url).status_code == 404
    approve_all(workspace)
    job = upload(workspace, "d.txt", b"New evidence arrived after the approval was given.")["job_id"]
    run(job, workspace)
    assert c.get(f"/v1/artifacts/{workspace}/review").json()["state"] == "pending"
    assert c.get(url).status_code == 404


def test_rejected_artifact_has_no_brief(workspace):
    r = c.post(f"/v1/artifacts/{workspace}/review", json={"decision": "rejected", "reviewer": "R", "note": "weak"})
    assert r.json()["state"] == "rejected" and "project_brief" not in r.json()["exports"]


def test_claim_ids_survive_a_rerun(workspace):
    ids = lambda: {x["claim_id"] for x in c.get(f"/v1/artifacts/{workspace}/review").json()["claims"]}
    before = ids()
    docs = [s["document_id"] for s in c.get(f"/v1/workspaces/{workspace}/sources").json()]
    job = c.post("/v1/pipelines/run", json={"source_ids": docs}).json()["job_id"]
    run_pipeline(job, docs, {})
    assert ids() == before


def test_pdf_without_text_gives_no_claims():
    wid = c.post("/v1/workspaces", json={}).json()["workspace_id"]
    up = upload(wid, "x.pdf", b"%PDF-1.4", "pdf")
    run(up["job_id"], wid)
    ex = c.get(f"/v1/artifacts/{wid}").json()["exports"]
    data = json.load(open(ex["evidence_review"]))
    assert data["claims"] == [] and data["sources_without_text"] == [up["document_id"]]


def test_paths_outside_uploads_are_refused_and_uploads_stay_inside():
    for path in ("/etc/passwd", "../../etc/passwd"):
        assert c.post("/v1/sources/json", json={"source_type": "text", "url_or_path": path}).status_code == 400
        assert c.post("/v1/sources", data={"source_type": "text", "url": path}).status_code == 400
    wid = c.post("/v1/workspaces", json={}).json()["workspace_id"]
    path = upload(wid, "../../evil.txt", b"text")["source"]["url_or_path"]
    assert os.path.dirname(os.path.realpath(path)) == os.path.realpath(os.environ["UPLOADS_DIR"])


def test_upload_size_limit(monkeypatch):
    monkeypatch.setattr("services.uploads.MAX_UPLOAD_BYTES", 4)
    r = c.post("/v1/sources", data={"source_type": "text"}, files={"file": ("a.txt", b"12345")})
    assert r.status_code == 413


def test_failed_run_is_reported(workspace):
    docs = c.get(f"/v1/workspaces/{workspace}/sources").json()
    os.remove(docs[0]["url_or_path"])
    ids = [d["document_id"] for d in docs]
    job = c.post("/v1/pipelines/run", json={"source_ids": ids}).json()["job_id"]
    with pytest.raises(FileNotFoundError):
        run_pipeline(job, ids, {})
    j = c.get(f"/v1/jobs/{job}").json()
    assert j["status"] == "failed" and j["stages"]["ingest"] == "failed" and j["error"]


def test_chunks_keep_all_text():
    text = " ".join(f"Sentence number {i} is here." for i in range(400)) + " " + "x" * 900
    chunks = rag.chunk_text(text)
    assert all(len(x) <= 300 for x in chunks)
    assert re.sub(r"\s", "", "".join(chunks)) == re.sub(r"\s", "", text)


class FakeReply:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": self.content}}]}


def fake_model(monkeypatch, *replies):
    calls, queue = [], list(replies)
    monkeypatch.setenv("LLM_BASE_URL", "http://model.test/v1/")

    def post(url, **kw):
        calls.append((url, kw["json"]))
        return FakeReply(queue.pop(0))

    monkeypatch.setattr(evidence.requests, "post", post)
    return calls


def test_model_claims_need_a_real_quote(monkeypatch):
    good = {"chunk_id": "c1", "text": "Time fell.", "quote": "time fell", "strength": 0.9}
    calls = fake_model(monkeypatch, "not json", json.dumps({"claims": [good, {**good, "quote": "invented"}]}))
    out = evidence.extract_claims([{"chunk_id": "c1", "text": "Reaction time fell."}])
    assert [x["span"] for x in out] == [[9, 18]]
    assert len(calls) == 2 and calls[0][0] == "http://model.test/v1/chat/completions"
    assert calls[0][1]["response_format"]["type"] == "json_schema"


def test_model_reply_outside_the_schema_fails(monkeypatch):
    fake_model(monkeypatch, "{}", '{"claims": [{"text": "x"}]}')
    with pytest.raises(ValueError, match="ClaimList"):
        evidence.extract_claims([{"chunk_id": "c1", "text": "Reaction time fell."}])


def test_model_contradictions_must_name_two_documents(monkeypatch):
    claims = [{"claim_id": i, "doc_id": d, "text": "t"} for i, d in (("a", "1"), ("b", "2"), ("c", "2"))]
    pairs = [("a", "b"), ("b", "c"), ("a", "zz")]
    fake_model(monkeypatch, json.dumps({"contradictions": [
        {"claim_a": x, "claim_b": y, "explanation": "differs"} for x, y in pairs]}))
    assert [(x["claim_a"], x["claim_b"]) for x in evidence.find_contradictions(claims)] == [("a", "b")]


def test_worker_loads_the_task_and_reads_the_same_queue():
    from celery_app import celery

    celery.loader.import_default_modules()
    assert "run_pipeline" in celery.tasks
    compose = ROOT / "docker-compose.yml"
    if compose.exists():  # not copied into the api image
        assert f"-Q {celery.conf.task_default_queue} " in compose.read_text()
