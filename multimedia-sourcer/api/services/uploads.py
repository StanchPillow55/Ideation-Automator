import os
import uuid

from fastapi import HTTPException, UploadFile

from services import ingestion

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "20")) * 1024 * 1024


async def save_upload(file: UploadFile) -> str:
    """Store an upload under a unique name inside UPLOADS_DIR and return its path."""
    name = os.path.basename((file.filename or "source").replace("\\", "/")) or "source"
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File is larger than MAX_UPLOAD_MB")
    os.makedirs(ingestion.UPLOADS_DIR, exist_ok=True)
    dest = os.path.join(ingestion.UPLOADS_DIR, f"{uuid.uuid4().hex[:8]}-{name}")
    with open(dest, "wb") as f:
        f.write(data)
    return dest


async def source_path(url: str | None, file: UploadFile | None) -> str:
    if file:
        return await save_upload(file)
    if not url:
        raise HTTPException(status_code=400, detail="Provide url or file")
    return checked_path(url)


def checked_path(path: str | None) -> str:
    try:
        return str(ingestion.allowed_path(path or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
