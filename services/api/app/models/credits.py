"""Credit account balances and the append-only credit ledger."""

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class CreditAccount(Base):
    """One row per user. Only app.services.credits may change it."""

    __tablename__ = "credit_accounts"
    __table_args__ = (
        CheckConstraint("available >= 0", name="ck_credit_available_nonneg"),
        CheckConstraint("reserved >= 0", name="ck_credit_reserved_nonneg"),
        CheckConstraint("lifetime_earned >= 0", name="ck_credit_earned_nonneg"),
        CheckConstraint("lifetime_spent >= 0", name="ck_credit_spent_nonneg"),
    )

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    available: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reserved: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lifetime_earned: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lifetime_spent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    user = relationship("User", back_populates="credit_account")


class CreditTransaction(Base):
    """Immutable ledger row. Types:

    earn    available += amount, lifetime_earned += amount
    reserve available -= amount, reserved += amount   (job submitted)
    spend   reserved  -= amount, lifetime_spent += amount (job settled)
    refund  reserved  -= amount, available += amount  (job failed / cancelled)
    """

    __tablename__ = "credit_transactions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_credit_tx_amount_positive"),
        CheckConstraint(
            "type IN ('earn','reserve','spend','refund')", name="ck_credit_tx_type"
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    job_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("jobs.id", ondelete="SET NULL"), index=True, nullable=True
    )
    task_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    node_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("nodes.id", ondelete="SET NULL"), index=True, nullable=True
    )
    type: Mapped[str] = mapped_column(String(16), index=True, nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    available_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reserved_after: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(
        String(160), unique=True, index=True, nullable=False
    )
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        index=True,
        nullable=False,
    )
