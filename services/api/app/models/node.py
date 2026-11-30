"""Worker Node ORM model."""

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Node(Base):
    """Registered compute worker device."""

    __tablename__ = "nodes"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    device_name: Mapped[str] = mapped_column(String(120), nullable=False)
    operating_system: Mapped[str] = mapped_column(String(120), nullable=False)
    cpu_model: Mapped[str] = mapped_column(String(200), nullable=False)
    cpu_cores: Mapped[int] = mapped_column(Integer, nullable=False)
    total_ram: Mapped[int] = mapped_column(BigInteger, nullable=False)
    available_ram: Mapped[int] = mapped_column(BigInteger, nullable=False)
    cpu_usage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ram_usage: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    gpu_info: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="offline", index=True, nullable=False)
    is_lending: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    current_workload: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    credential_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    last_heartbeat: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    user = relationship("User", back_populates="nodes")
    tasks = relationship("Task", back_populates="assigned_node")

