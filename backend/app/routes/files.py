"""File transfer.

POST /api/v1/assets          a signed-in user uploads a job input (multipart "file")
GET  /api/v1/files/{id}      download through a signed URL (workers and browsers)
POST /api/v1/files?token=…   a worker uploads a task output; the token binds it to one
                             task that is currently assigned to that worker's machine
"""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.asset import Asset
from app.models.job import Job
from app.models.task import Task
from app.models.user import User
from app.schemas.job import AssetOut
from app.services import storage
from app.services.security import get_current_user

router = APIRouter(tags=["Files"])

ACTIVE = ("assigned", "running")


@router.post("/api/v1/assets", response_model=AssetOut, status_code=status.HTTP_201_CREATED)
async def upload_asset(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Upload an input file (video, .blend, zip of photos, CSV…) for a job."""
    try:
        asset = await storage.save_upload(db, file, owner_id=current_user.id, kind="input")
    except storage.UploadTooLarge:
        from app.config import get_settings

        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Files can be at most {get_settings().max_upload_mb:,} MB.",
        )
    await db.commit()
    return AssetOut(
        id=asset.id, filename=asset.filename, size_bytes=asset.size_bytes,
        content_type=asset.content_type, sha256=asset.sha256, created_at=asset.created_at,
    )


@router.get("/api/v1/files/{asset_id}")
async def download_file(
    asset_id: str,
    exp: int = Query(...),
    sig: str = Query(..., max_length=64),
    db: AsyncSession = Depends(get_db),
):
    if not storage.verify_download(asset_id, exp, sig):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This download link is invalid or has expired.")
    asset = (await db.execute(select(Asset).where(Asset.id == asset_id))).scalar_one_or_none()
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found.")
    path = storage.asset_path(asset)
    if not path.exists():
        raise HTTPException(status.HTTP_410_GONE, "This file is no longer stored.")
    inline = asset.content_type.startswith(("image/", "video/", "text/"))
    return FileResponse(
        path,
        media_type=asset.content_type,
        filename=asset.filename,
        content_disposition_type="inline" if inline else "attachment",
    )


@router.post("/api/v1/files", status_code=status.HTTP_201_CREATED)
async def worker_upload(
    token: str = Query(..., max_length=300),
    name: str = Form(..., max_length=64),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    parsed = storage.parse_upload_token(token)
    if parsed is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Upload token is invalid or has expired.")
    task_id, node_id = parsed
    task = (await db.execute(select(Task).where(Task.id == task_id))).scalar_one_or_none()
    if task is None or task.assigned_node_id != node_id or task.status not in ACTIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "This task is no longer assigned to your machine.")
    owner = (await db.execute(select(Job.user_id).where(Job.id == task.job_id))).scalar_one_or_none()
    try:
        asset = await storage.save_upload(
            db, file, owner_id=owner, kind="output", job_id=task.job_id, task_id=task.id,
        )
    except storage.UploadTooLarge:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Output file is too large.")
    await db.commit()
    return {"asset_id": asset.id, "name": name, "size_bytes": asset.size_bytes, "sha256": asset.sha256}
