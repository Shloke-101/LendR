"""Content-addressed file storage plus signed URLs.

Files are stored under STORAGE_DIR/<sha[:2]>/<sha>. The API never trusts a client
path: every download goes through an Asset row, and every worker upload is bound to
one task by an HMAC-signed token. A signed URL is a relative path, so workers prefix
their own API address and browsers use the page's origin.

This is a local-disk backend. The interface (save, path, signed URLs) is what an
S3/MinIO backend would implement for multi-server deployments.
"""

import hashlib
import hmac
import mimetypes
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import BinaryIO, Optional

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.asset import Asset

CHUNK = 1024 * 1024


class UploadTooLarge(Exception):
    pass


def storage_root() -> Path:
    root = Path(get_settings().storage_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def scratch_dir() -> Path:
    path = storage_root() / "_tmp"
    path.mkdir(parents=True, exist_ok=True)
    return path


def asset_path(asset: Asset) -> Path:
    return storage_root() / asset.storage_key


def _content_type(filename: str) -> str:
    return mimetypes.guess_type(filename)[0] or "application/octet-stream"


def safe_filename(name: str, fallback: str = "file") -> str:
    base = os.path.basename((name or "").replace("\\", "/")).strip()
    cleaned = "".join(c for c in base if c.isalnum() or c in "._- ()").strip(" .")
    return (cleaned or fallback)[:200]


def _commit_temp(tmp: Path, digest: str) -> str:
    key = f"{digest[:2]}/{digest}"
    dest = storage_root() / key
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        tmp.unlink(missing_ok=True)
    else:
        os.replace(tmp, dest)
    return key


def store_path(src: Path, *, move: bool = True) -> tuple[str, str, int]:
    """Store a local file; returns (storage_key, sha256, size)."""
    h = hashlib.sha256()
    size = 0
    with open(src, "rb") as fh:
        while chunk := fh.read(CHUNK):
            h.update(chunk)
            size += len(chunk)
    digest = h.hexdigest()
    if move:
        tmp = src
    else:
        fd, tmp_name = tempfile.mkstemp(dir=scratch_dir())
        os.close(fd)
        tmp = Path(tmp_name)
        shutil.copyfile(src, tmp)
    return _commit_temp(tmp, digest), digest, size


def store_stream(stream: BinaryIO, max_bytes: int) -> tuple[str, str, int]:
    """Copy a stream into storage while hashing; raises UploadTooLarge past max_bytes."""
    h = hashlib.sha256()
    size = 0
    fd, tmp_name = tempfile.mkstemp(dir=scratch_dir())
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out:
            while chunk := stream.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise UploadTooLarge()
                h.update(chunk)
                out.write(chunk)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return _commit_temp(tmp, h.hexdigest()), h.hexdigest(), size


async def save_upload(
    db: AsyncSession,
    upload: UploadFile,
    *,
    owner_id: Optional[str],
    kind: str,
    job_id: Optional[str] = None,
    task_id: Optional[str] = None,
    max_bytes: Optional[int] = None,
) -> Asset:
    import asyncio

    limit = max_bytes or get_settings().max_upload_mb * 1024 * 1024
    key, digest, size = await asyncio.to_thread(store_stream, upload.file, limit)
    filename = safe_filename(upload.filename or "upload")
    asset = Asset(
        owner_id=owner_id,
        job_id=job_id,
        task_id=task_id,
        kind=kind,
        filename=filename,
        content_type=_content_type(filename),
        size_bytes=size,
        sha256=digest,
        storage_key=key,
    )
    db.add(asset)
    await db.flush()
    return asset


async def register_file(
    db: AsyncSession,
    src: Path,
    *,
    filename: str,
    owner_id: Optional[str],
    kind: str,
    job_id: Optional[str] = None,
) -> Asset:
    """Move a file the coordinator produced into storage and record it."""
    import asyncio

    key, digest, size = await asyncio.to_thread(store_path, src, move=True)
    filename = safe_filename(filename)
    asset = Asset(
        owner_id=owner_id,
        job_id=job_id,
        kind=kind,
        filename=filename,
        content_type=_content_type(filename),
        size_bytes=size,
        sha256=digest,
        storage_key=key,
    )
    db.add(asset)
    await db.flush()
    return asset


# ------------------------------------------------------------------ signing
def _sign(message: str) -> str:
    secret = get_settings().jwt_secret_key.encode("utf-8")
    return hmac.new(secret, message.encode("utf-8"), hashlib.sha256).hexdigest()[:40]


def signed_download_path(asset_id: str, ttl: Optional[int] = None) -> str:
    exp = int(time.time()) + (ttl or get_settings().file_url_ttl_seconds)
    return f"/api/v1/files/{asset_id}?exp={exp}&sig={_sign(f'get:{asset_id}:{exp}')}"


def verify_download(asset_id: str, exp: int, sig: str) -> bool:
    if exp < time.time():
        return False
    return hmac.compare_digest(_sign(f"get:{asset_id}:{exp}"), sig)


def upload_token(task_id: str, node_id: str, ttl: Optional[int] = None) -> str:
    exp = int(time.time()) + (ttl or get_settings().file_url_ttl_seconds)
    return f"{task_id}.{node_id}.{exp}.{_sign(f'put:{task_id}:{node_id}:{exp}')}"


def parse_upload_token(token: str) -> Optional[tuple[str, str]]:
    try:
        task_id, node_id, exp_s, sig = token.split(".")
        exp = int(exp_s)
    except ValueError:
        return None
    if exp < time.time():
        return None
    if not hmac.compare_digest(_sign(f"put:{task_id}:{node_id}:{exp}"), sig):
        return None
    return task_id, node_id
