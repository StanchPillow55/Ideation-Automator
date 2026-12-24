from fastapi.testclient import TestClient; from app import app; from db import init_db; from tasks import run_pipeline; import os
c=TestClient(app); SAMPLES=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),"samples")
def test_pipeline():
    init_db()
    pdf=c.post("/v1/sources/json",json={"source_type":"pdf","url_or_path":os.path.join(SAMPLES,"sample.pdf")}).json()["id"]
    text=c.post("/v1/sources/json",json={"source_type":"text","url_or_path":os.path.join(SAMPLES,"notes.txt")}).json()["id"]
    markdown=c.post("/v1/sources/json",json={"source_type":"markdown","url_or_path":os.path.join(SAMPLES,"notes.md")}).json()["id"]
    job=c.post("/v1/pipelines/run",json={"source_ids":[pdf,text,markdown],"export_options":{}}).json()["job_id"]
    run_pipeline(job,[pdf,text,markdown],{})
    j=c.get(f"/v1/jobs/{job}").json(); assert j["status"]=="completed"; ex=j["result"]["exports"]
    assert all(os.path.exists(ex[k]) for k in ["pptx","pdf","html","md","json"])

def test_workspace_document_routes(monkeypatch):
    init_db()
    monkeypatch.setattr("routers.workspaces.run_pipeline.delay",lambda *args,**kwargs: None)
    ws=c.post("/v1/workspaces",json={"title":"Smoke Workspace","thesis":"Route smoke test"}).json()
    wid=ws["workspace_id"]
    assert c.get("/v1/workspaces").status_code==200
    assert c.get(f"/v1/workspaces/{wid}").json()["workspace_id"]==wid
    with open(os.path.join(SAMPLES,"notes.md"),"rb") as f:
        uploaded=c.post(f"/v1/workspaces/{wid}/sources/upload",data={"source_type":"markdown"},files={"file":("notes.md",f,"text/markdown")}).json()
    doc_id=uploaded["document_id"]
    sources=c.get(f"/v1/workspaces/{wid}/sources").json()
    assert any(s["document_id"]==doc_id for s in sources)
    doc=c.get(f"/v1/documents/{doc_id}").json()
    assert doc["document_id"]==doc_id
    assert c.get(f"/v1/documents/{doc_id}/chunks").status_code==200
