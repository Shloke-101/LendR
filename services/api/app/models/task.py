"""Task ORM model representing one schedulable chunk of a Job."""

import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Task(Base):
    """Individual computational chunk assigned to a worker node."""

    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    job_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("jobs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    task_index: Mapped[int] = mapped_column(Integer, nullable=False)
    assigned_node_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("nodes.id", ondelete="SET NULL"), index=True, nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    input_data: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    output_data: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    phase: Mapped[str] = mapped_column(String(32), default="main", nullable=False)
    # Work units (frames, minutes, images...) this task represents; price = units x
    # unit price x the assigned machine's rate multiplier, fixed at assignment.
    units: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    price: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    requires: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    timeout_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Verification copies must run on a machine with a different owner.
    exclude_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    assigned_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    job = relationship("Job", back_populates="tasks")
    assigned_node = relationship("Node", back_populates="tasks")

