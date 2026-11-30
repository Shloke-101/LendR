"""User compute policy settings ORM model."""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class UserSettings(Base):
    """Resource and safety limits configured by a user."""

    __tablename__ = "user_settings"

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    max_cpu_percent: Mapped[int] = mapped_column(Integer, default=80, nullable=False)
    max_ram_percent: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    idle_only_mode: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    start_automatically: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    battery_restrictions: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    temperature_restrictions: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    user = relationship("User", back_populates="settings")

