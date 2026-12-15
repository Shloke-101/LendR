"""Machine (worker node) ORM model.

A machine is created from the dashboard ("Add machine"). It stays offline until a
worker agent authenticates with the machine's connect key and opens a WebSocket.
Status is driven only by that live connection and its heartbeats:

  offline  no live worker connection
  online   connected, idle, sharing
  paused   connected, idle, NOT sharing
  busy     connected and running a task
"""

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Node(Base):
    __tablename__ = "nodes"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    device_name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Hardware fields are reported by the worker on connect; empty until then.
    operating_system: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    cpu_model: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    cpu_cores: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_ram: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    available_ram: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    cpu_usage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ram_usage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    gpu_info: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    worker_version: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="offline", index=True, nullable=False)
    is_lending: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    current_workload: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    credential_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    # What the worker can run, reported on connect: python, numpy, pillow, ffmpeg,
    # blender, whisper, gpu, docker. Each workload lists the capabilities it needs.
    capabilities: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    # ---- Marketplace listing, set by the owner ----
    # Price relative to each workload's market unit price (1.0 = market rate).
    rate_multiplier: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    # Credits per hour for renting the whole machine; NULL = not rentable.
    hourly_rate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # public: anyone can use it; circle: only members of circle_id.
    visibility: Mapped[str] = mapped_column(String(16), default="public", nullable=False)
    circle_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("circles.id", ondelete="SET NULL"), nullable=True
    )
    # Workload types the owner accepts; NULL = every type the machine can run.
    accepted_workloads: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    # ---- Reputation ----
    verified_tasks: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_verifications: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    first_connected_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_heartbeat: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    user = relationship("User", back_populates="nodes")
    tasks = relationship("Task", back_populates="assigned_node")

    @property
    def reputation(self) -> int:
        """0-100 score: verified work raises it, failed verification drops it sharply."""
        good, bad = self.verified_tasks, self.failed_verifications
        return round(100 * (good + 1) / (good + 1 + 10 * bad)) if (good or bad) else 100

    @property
    def public_id(self) -> str:
        """Anonymised identifier shown to other users in the marketplace."""
        return f"node-{self.id.replace('-', '')[:6]}"
