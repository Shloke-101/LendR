"""Stored files: job inputs uploaded by users, task outputs uploaded by workers, and
files the coordinator produces (data shards, merged results, previews).

Bytes live in the storage directory (app.services.storage), addressed by SHA-256.
Workers and browsers fetch them through short-lived signed URLs.
"""

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import BigInteger, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    # The user the file belongs to (NULL for platform-owned files).
    owner_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=True
    )
    job_id: Mapped[Optional[str]] = mapped_column(String(36), index=True, nullable=True)
    # Set for files a worker uploaded as the output of a task.
    task_id: Mapped[Optional[str]] = mapped_column(String(36), index=True, nullable=True)
    # input | output | internal | result | preview
    kind: Mapped[str] = mapped_column(String(16), default="input", nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), default="application/octet-stream", nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
