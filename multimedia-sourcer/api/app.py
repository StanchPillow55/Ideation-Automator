import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from db import init_db
from routers import claims, documents, packs, pipelines, reviews, sources, workspaces

EXPORTS_DIR = os.getenv("EXPORTS_DIR", "/data/exports")
# StaticFiles checks the directory at import time, before any startup hook runs.
os.makedirs(EXPORTS_DIR, exist_ok=True)

app = FastAPI(title="research-ops-agent API", version="0.1.0")
origin = os.getenv("CORS_ALLOW_ORIGIN", "*")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin],
    allow_credentials=origin != "*",
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup():
    init_db()


for router, tag in [
    (sources.router, "sources"),
    (pipelines.router, "pipelines"),
    (packs.router, "artifacts"),
    (reviews.router, "review"),
    (workspaces.router, "workspaces"),
    (documents.router, "documents"),
    (claims.router, "claims"),
]:
    app.include_router(router, prefix="/v1", tags=[tag])
app.mount("/exports", StaticFiles(directory=EXPORTS_DIR), name="exports")


@app.get("/health")
def health():
    return {"status": "ok"}
