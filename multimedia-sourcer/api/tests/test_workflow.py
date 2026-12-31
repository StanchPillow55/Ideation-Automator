import csv
import io
import json
import os
import re
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject, StreamObject
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app import app
from db import SessionLocal, init_db
from models import Claim, Document
from services import evidence, pdf_text, rag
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


PICTURE = object()
P1 = "Results\nThe pilot program improved reaction time by 12 percent in the second\nweek of the trial."
P3 = "Every participant finished the full program."


def make_pdf(*pages):
    """A PDF with one page per argument: lines of text, a picture filling the page as in a scan, or a pair of both."""
    out = io.BytesIO()
    pdf = canvas.Canvas(out)
    for page in pages:
        for part in page if isinstance(page, tuple) else (page,):
            if part is PICTURE:
                pdf.drawImage(ImageReader(Image.new("RGB", (20, 20), "gray")), 0, 0, 595, 842)
            else:
                for i, line in enumerate(part.split("\n")):
                    pdf.drawString(72, 770 - 14 * i, line)
        pdf.showPage()
    pdf.save()
    return out.getvalue()


def written(writer):
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def encrypted_pdf(password, aes=False):
    writer = PdfWriter(clone_from=io.BytesIO(make_pdf(P3)))
    writer.encrypt(password, "owner", algorithm="RC4-128")
    if aes:  # pypdf cannot write AES without another package, so only declare it
        method = DictionaryObject({NameObject("/CFM"): NameObject("/AESV2"), NameObject("/Length"): NumberObject(16)})
        writer._encrypt_entry.update({
            NameObject("/V"): NumberObject(4), NameObject("/R"): NumberObject(4),
            NameObject("/CF"): DictionaryObject({NameObject("/StdCF"): method}),
            NameObject("/StmF"): NameObject("/StdCF"), NameObject("/StrF"): NameObject("/StdCF"),
        })
    return written(writer)


def compressed(writer, data):
    """Add page content that is declared to be zlib data."""
    stream = StreamObject()
    stream._data = data
    stream[NameObject("/Filter")] = NameObject("/FlateDecode")
    return writer._add_object(stream)


def slow_pdf():
    """A page of text, then a page of a few kilobytes that holds 10 MB of drawing commands."""
    writer = PdfWriter(clone_from=io.BytesIO(make_pdf(P3, "x")))
    data = zlib.compress(b"BT /F1 12 Tf " + b"(aaaaaaaaaa) Tj " * 625_000 + b"ET")
    writer.pages[1][NameObject("/Contents")] = compressed(writer, data)
    return written(writer)


def damaged_page_pdf():
    """The data of page 2 is unreadable; page 1 has a readable and an unreadable part."""
    writer = PdfWriter(clone_from=io.BytesIO(make_pdf(P3, "This page is lost.")))
    writer.pages[1]["/Contents"].get_object()._data = b"not compressed data"
    page = writer.pages[0]
    page[NameObject("/Contents")] = ArrayObject([page.raw_get("/Contents"), compressed(writer, b"not compressed")])
    return written(writer)


def run_pdf(data, *others):
    """Run the pipeline on one PDF, after text sources, and return the workspace, document, job and review."""
    wid = c.post("/v1/workspaces", json={"title": "PDF review"}).json()["workspace_id"]
    for i, other in enumerate(others):
        upload(wid, f"{i}.txt", other)
    up = upload(wid, "paper.pdf", data, "pdf")
    job = run(up["job_id"], wid)
    assert job["status"] == "completed", job
    return wid, up["document_id"], job, c.get(f"/v1/artifacts/{wid}/review").json()


def test_pdf_without_text_gives_no_claims():
    wid, doc, job, review = run_pdf(make_pdf(PICTURE, PICTURE))
    ex = c.get(f"/v1/artifacts/{wid}").json()["exports"]
    data = json.load(open(ex["evidence_review"]))
    assert data["claims"] == [] and data["sources_without_text"] == [doc]
    assert review["source_notes"] == data["source_notes"] == job["result"]["source_notes"]
    note = data["source_notes"][0]["note"]
    assert "Pages 1-2 of 2" in note and "only pictures" in note and "OCR" in note


def test_pdf_claims_name_their_page_everywhere():
    wid, doc, _, review = run_pdf(make_pdf(P1, PICTURE, P3), A)
    pages = {cl["text"]: cl["support_span"].get("page") for cl in review["claims"] if cl["doc_id"] == doc}
    joined = P1.split("\n", 1)[1].replace("\n", " ")
    assert pages == {joined: 1, P3: 3}
    assert all(cl["citation_verified"] for cl in review["claims"])
    for cl in review["claims"]:
        page = cl["support_span"].get("page")
        assert cl["citation_key"] == f"{cl['doc_id']}:{cl['chunk_id']}" + (f", p. {page}" if page else "")
        assert ("page" in cl["support_span"]) == (cl["doc_id"] == doc)
        api = c.get(f"/v1/claims/{cl['claim_id']}/evidence").json()
        assert api["support_span"] == cl["support_span"] and api["citation_key"] == cl["citation_key"]
    ex = approve_all(wid).json()["exports"]
    for name in ("project_brief", "literature_matrix", "evidence_review", "json"):
        text = open(ex[name], encoding="utf-8").read()
        assert ", p. 3" in text and ", p. 1" in text, name
    followups = json.load(open(ex["followups"]))
    note = next(i for i in followups if i["type"] == "extract_text")
    assert note["document_id"] == doc and "Page 2 of 3" in note["question"]
    assert json.load(open(ex["evidence_review"]))["sources_without_text"] == []


@pytest.mark.parametrize("foot", [
    "1", "Page 1", "1 of 2", "1 | Page", "Hospital trust, yearly report 1", "Hospital trust, yearly report\n- 1 -",
])
def test_page_numbers_and_running_heads_stay_out_of_sentences(foot):
    head = "Falls among patients in twenty hospital wards"
    page1 = f"{head}\nThe trial used two wards. Across both wards the staff\nrecorded a total number of patients of\n{foot}"
    page2 = f"{head}\neighteen. The committee found this result very\nencouraging.\n{foot.replace('1', '2')}"
    _, _, _, review = run_pdf(make_pdf(page1, page2))
    texts = {cl["text"] for cl in review["claims"]}
    assert texts == {
        "The trial used two wards.", "Across both wards the staff recorded a total number of patients of",
        "The committee found this result very encouraging.",
    }


def test_page_number_on_a_single_page_is_not_joined():
    text = "Both wards together\nrecorded a total number of"
    for foot in ("1", "Page 1 of 1", "1\nNorth\nEast\nWest"):
        assert pdf_text._join_pages([f"{text}\n{foot}"]) == [text.replace("\n", " ") + "\n" + foot]


def test_wrapped_lines_are_joined_and_unusable_characters_dropped():
    raw = "The yearly meas-\nurements were\x03 repeated\nin May \ud800\nand June."
    assert pdf_text._join_pages([pdf_text._clean(raw)]) == ["The yearly meas-urements were repeated in May ?\nand June."]


def test_scan_with_a_stamp_is_reported():
    stamp = "Downloaded from the city library on 3 May 2024."
    _, _, _, review = run_pdf(make_pdf(P3, (PICTURE, stamp), (PICTURE, "3"), (PICTURE, "\n".join([P3] * 6))))
    [note] = review["source_notes"]
    assert note["has_text"] and note["note"].startswith("Pages 2-3 of 4: only a few words and a picture")


def test_text_without_spaces_is_reported():
    _, _, _, review = run_pdf(make_pdf(P3, "7KHMROO" * 10 + "\n" + "QXPEHU" * 10))
    assert "Page 2 of 2: read, but there are almost no spaces" in review["source_notes"][0]["note"]
    assert not pdf_text._no_words("\u7814\u7a76" * 100)  # Chinese is written without spaces


def test_draft_pdf_prints_the_whole_citation():
    _, _, _, review = run_pdf(make_pdf(*[P3] * 11, "The nap group cut its mean reaction time by twelve units."))
    [key] = [cl["citation_key"] for cl in review["claims"] if "nap group" in cl["text"]]
    draft = " ".join(" ".join(page.extract_text() for page in PdfReader(review["exports"]["pdf"]).pages).split())
    assert key.endswith(", p. 12") and f"by twelve units. ({key})" in draft


@pytest.mark.parametrize("data, words", [
    (b"%PDF-1.4", "damaged or is not a PDF"),
    (b"", "damaged or is not a PDF"),
    (b"Plain text under a wrong name.", "damaged or is not a PDF"),
    (make_pdf(P1, P3)[:900], "damaged or is not a PDF"),
    (written(PdfWriter()), "no pages"),
    (encrypted_pdf("secret"), "protected with a password"),
    (encrypted_pdf("", aes=True), "encrypted with AES"),
    (make_pdf(""), "Page 1 of 1: without text."),
], ids=["cut off header", "empty file", "text file", "cut in half", "zero pages", "password", "AES", "blank page"])
def test_unreadable_pdf_says_why_and_does_not_stop_other_sources(data, words):
    _, doc, _, review = run_pdf(data, A)
    assert len(review["claims"]) == 2 and all(cl["doc_id"] != doc for cl in review["claims"])
    [note] = review["source_notes"]
    assert note["document_id"] == doc and not note["has_text"] and words in note["note"]


def test_missing_pdf_file_does_not_stop_other_sources():
    wid, doc, _, _ = run_pdf(make_pdf(P3), A)
    sources = c.get(f"/v1/workspaces/{wid}/sources").json()
    os.remove(sources[1]["url_or_path"])
    job = c.post("/v1/pipelines/run", json={"source_ids": [doc]}).json()["job_id"]
    assert run(job, wid)["status"] == "completed"
    review = c.get(f"/v1/artifacts/{wid}/review").json()
    assert len(review["claims"]) == 2 and "could not be opened" in review["source_notes"][0]["note"]


def test_pdf_with_an_empty_password_is_read():
    _, _, _, review = run_pdf(encrypted_pdf(""))
    assert [cl["text"] for cl in review["claims"]] == [P3] and review["source_notes"] == []


def test_damaged_pages_are_named():
    _, _, _, review = run_pdf(damaged_page_pdf())
    assert [cl["text"] for cl in review["claims"]] == [P3]
    note = review["source_notes"][0]["note"]
    assert "Page 1 of 2: read, but some text may be missing" in note
    assert "Page 2 of 2: not read, because that part of the file is damaged" in note


@pytest.mark.parametrize("limit, value, data, words", [
    ("MAX_PAGES", 1, make_pdf(P3, "a", "b"), "Pages 2-3 of 3: not read: the limit is 1 pages"),
    ("MAX_CHARS", 50, make_pdf(P3, "a" * 20, "b"), "Pages 2-3 of 3: not read: the limit is 50 characters"),
    ("MAX_SECONDS", 5, slow_pdf(), "Page 2 of 2: not read: reading was stopped after 5 seconds"),
], ids=["pages", "characters", "time"])
def test_pdf_limits_keep_the_pages_read_and_name_the_rest(monkeypatch, limit, value, data, words):
    monkeypatch.setattr(pdf_text, limit, value)
    _, _, _, review = run_pdf(data)
    assert [cl["text"] for cl in review["claims"]] == [P3]
    [note] = review["source_notes"]
    assert note["has_text"] and words in note["note"]


@pytest.mark.skipif(sys.platform != "linux", reason="the memory limit is only enforced on Linux")
def test_pdf_memory_limit(monkeypatch):
    monkeypatch.setattr(pdf_text, "MAX_MEMORY", 150 * 1024 ** 2)
    _, _, _, review = run_pdf(slow_pdf())
    assert [cl["text"] for cl in review["claims"]] == [P3]
    assert "Page 2 of 2: not read: reading needed too much memory" in review["source_notes"][0]["note"]


def test_crash_of_the_pdf_reader_keeps_the_pages_read(monkeypatch):
    lines = json.dumps({"total": 2}) + "\n" + json.dumps({"kind": "text", "text": P3}) + '\n{"kind": "te'
    crashed = subprocess.CompletedProcess([], -11, stdout=lines.encode())
    monkeypatch.setattr(pdf_text.subprocess, "run", lambda *a, **k: crashed)
    assert pdf_text.read_pdf("any.pdf") == (P3, "Page 2 of 2: not read: the PDF reader stopped unexpectedly.")


def test_pdf_stored_before_pdfs_were_read_is_reported_until_a_file_is_added():
    wid, doc, _, _ = run_pdf(make_pdf(A.decode()))
    with SessionLocal() as s:
        d = s.get(Document, doc)
        d.raw_text, d.media = "Stub extracted text from PDF file: paper.pdf.", []
        s.query(Claim).filter(Claim.doc_id == doc).delete()
        s.commit()
    before = c.get(f"/v1/artifacts/{wid}/review").json()
    assert before["claims"] == [] and "Add another file to this workspace" in before["source_notes"][0]["note"]
    run(upload(wid, "b.txt", B)["job_id"], wid)
    review = c.get(f"/v1/artifacts/{wid}/review").json()
    assert review["source_notes"] == [] and review["state"] == "pending" and len(review["contradictions"]) == 1
    assert {cl["support_span"].get("page") for cl in review["claims"] if cl["doc_id"] == doc} == {1}
    assert ", p. 1" in open(approve_all(wid).json()["exports"]["literature_matrix"]).read()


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
