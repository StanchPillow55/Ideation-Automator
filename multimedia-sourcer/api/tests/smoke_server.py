"""Start the API for scripts/e2e_smoke.sh without Docker: SQLite, no queue, no object storage, no model."""
import os

os.environ["CELERY_EAGER"] = "1"  # run the pipeline inside the request instead of in a worker

import conftest  # noqa: E402,F401  (sets the temporary folders and lets SQLite store JSON)
import uvicorn  # noqa: E402

from app import app  # noqa: E402
from services import export  # noqa: E402

export.upload_to_minio = lambda path: path
export.delete_from_minio = lambda key: None

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
