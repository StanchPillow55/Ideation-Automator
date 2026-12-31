"""Uploads, reviews and runs that happen at the same time. SQLite has no row locks, so these need the real Postgres."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import tasks
from app import app
from db import SessionLocal, engine, init_db
from models import ArtifactReview, Job, SlidePack
from services import evidence

pytestmark = pytest.mark.skipif(engine.dialect.name != "postgresql", reason="needs Postgres")


@pytest.fixture(scope="module")
def c():
    init_db()
    with TestClient(app) as client:  # one event loop for all requests, like the real server
        yield client


@pytest.fixture
def wid(c):
    wid = c.post("/v1/workspaces", json={"title": "Locks"}).json()["workspace_id"]
    run(upload(c, wid, "first"), wid)
    return wid


def upload(c, wid, word):
    data = f"The {word} source has exactly one plain sentence.".encode()
    r = c.post(f"/v1/workspaces/{wid}/sources/upload", data={"source_type": "text"}, files={"file": (f"{word}.txt", data)})
    assert r.status_code == 200, r.text
    return r.json()["job_id"]


def run(job_id, wid):
    with SessionLocal() as s:
        ids = list(s.get(Job, job_id).source_ids)
    tasks.run_pipeline(job_id, ids, {"pack_id": wid})
    return status(job_id)


def status(job_id):
    with SessionLocal() as s:
        return s.get(Job, job_id).status


def texts(c, wid):
    return sorted(x["text"].split()[1] for x in c.get(f"/v1/artifacts/{wid}/review").json()["claims"])


def wait_for_blocked(count=1):
    """Until this many connections wait for a lock."""
    for _ in range(100):
        with engine.connect() as con:
            if con.execute(text("select count(*) from pg_stat_activity where wait_event_type = 'Lock'")).scalar() >= count:
                return
        time.sleep(0.05)
    raise AssertionError("nothing waited for the lock")


def test_uploads_at_the_same_time_are_all_kept(c, wid):
    words = ["second", "third", "fourth", "fifth"]
    with ThreadPoolExecutor(4) as pool:
        jobs = list(pool.map(lambda w: upload(c, wid, w), words))
    with ThreadPoolExecutor(4) as pool:
        states = sorted(pool.map(lambda j: run(j, wid), jobs))
    assert states == ["completed", "skipped", "skipped", "skipped"]
    assert texts(c, wid) == sorted(["first", *words])


def test_server_answers_while_an_upload_waits_for_the_lock(c, wid):
    with SessionLocal() as holder, ThreadPoolExecutor(2) as pool:
        holder.get(SlidePack, wid, with_for_update=True)
        waiting = pool.submit(upload, c, wid, "second")
        try:
            wait_for_blocked()
            assert pool.submit(lambda: c.get("/v1/workspaces").status_code).result(timeout=5) == 200
            assert not waiting.done()
        finally:
            holder.rollback()
        assert waiting.result(timeout=10)


def test_the_same_job_delivered_twice_runs_once(wid, c, monkeypatch):
    job_id, calls, find = upload(c, wid, "second"), [], evidence.find_contradictions
    monkeypatch.setattr(evidence, "find_contradictions", lambda claims: calls.append(1) or time.sleep(0.3) or find(claims))
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: run(job_id, wid), range(2)))
    assert calls == [1] and status(job_id) == "completed"


def test_upload_waits_for_an_approval_and_then_withdraws_it(c, wid):
    ids = [x["claim_id"] for x in c.get(f"/v1/artifacts/{wid}/review").json()["claims"]]
    c.post(f"/v1/artifacts/{wid}/review/claims", json={"decisions": {i: "approved" for i in ids}})
    started, go, final = threading.Event(), threading.Event(), tasks.ex.save_project_brief

    def slow(*args):
        started.set()
        go.wait(10)
        return final(*args)

    with pytest.MonkeyPatch.context() as m, ThreadPoolExecutor(2) as pool:
        m.setattr(tasks.ex, "save_project_brief", slow)
        approval = pool.submit(c.post, f"/v1/artifacts/{wid}/review", json={"decision": "approved", "reviewer": "Ada"})
        assert started.wait(10)
        waiting = pool.submit(upload, c, wid, "second")
        try:
            wait_for_blocked()
        finally:
            go.set()
        assert approval.result(timeout=10).json()["state"] == "approved"
        waiting.result(timeout=10)
    assert c.get(f"/v1/artifacts/{wid}/review").json()["state"] == "pending"
    assert c.get(f"/exports/project_brief-{wid}.md").status_code == 404


def test_upload_during_the_swap_is_not_lost(c, wid, monkeypatch):
    job_id, started, go, withdraw = upload(c, wid, "second"), threading.Event(), threading.Event(), tasks.withdraw

    def slow(*args):
        started.set()
        go.wait(10)
        withdraw(*args)

    monkeypatch.setattr(tasks, "withdraw", slow)
    with ThreadPoolExecutor(2) as pool:
        running = pool.submit(run, job_id, wid)
        assert started.wait(10)
        waiting = pool.submit(upload, c, wid, "third")
        try:
            wait_for_blocked()
        finally:
            go.set()
        assert running.result(timeout=10) == "completed"
        later = waiting.result(timeout=10)
    assert [s["read"] for s in c.get(f"/v1/workspaces/{wid}/sources").json()] == [True, True, False]
    assert run(later, wid) == "completed" and texts(c, wid) == ["first", "second", "third"]


def test_refused_review_and_upload_do_not_block_each_other(c, wid):
    with ThreadPoolExecutor(6) as pool:
        refused = [pool.submit(c.post, f"/v1/artifacts/{wid}/review", json={"decision": "approved", "reviewer": "Ada"}) for _ in range(6)]
        jobs = [pool.submit(upload, c, wid, f"number{i}") for i in range(4)]
        assert {r.result(timeout=20).status_code for r in refused} == {409}
        assert all(j.result(timeout=20) for j in jobs)


def test_failed_and_finished_run_of_one_workspace_do_not_block_each_other(c, wid, monkeypatch):
    first, second = upload(c, wid, "second"), upload(c, wid, "third")
    with ThreadPoolExecutor(2) as pool:
        failing = pool.submit(tasks._fail, SessionLocal(), first, "stopped")
        assert run(second, wid) == "completed"
        failing.result(timeout=10)
    assert status(first) == "failed" and texts(c, wid) == ["first", "second", "third"]
    with SessionLocal() as s:
        assert s.get(ArtifactReview, wid).state == "pending"
