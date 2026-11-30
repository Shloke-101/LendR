"""Auditable, idempotent LendR Points (LP) ledger service."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.points import PointsTransaction


async def compute_points_summary(db: AsyncSession, user_id: str) -> dict:
    """Compute spendable, lifetime earned/spent, reserved, and unlock state from ledger."""
    settings = get_settings()
    threshold = settings.borrow_unlock_threshold_lp

    result = await db.execute(
        select(PointsTransaction).where(PointsTransaction.user_id == user_id)
    )
    txs = result.scalars().all()

    lifetime_earned = 0
    lifetime_spent = 0
    reserved_balance = 0

    for tx in txs:
        if tx.transaction_type == "reward":
            lifetime_earned += tx.amount
        elif tx.transaction_type == "reserve":
            reserved_balance += tx.amount
        elif tx.transaction_type == "release":
            reserved_balance -= tx.amount
        elif tx.transaction_type == "spend":
            reserved_balance -= tx.amount
            lifetime_spent += tx.amount

    reserved_balance = max(0, reserved_balance)
    spendable_balance = max(0, lifetime_earned - lifetime_spent - reserved_balance)
    borrow_unlocked = lifetime_earned >= threshold
    progress_percent = min(100.0, round((lifetime_earned / threshold) * 100.0, 2))

    return {
        "spendable_balance": spendable_balance,
        "lifetime_earned": lifetime_earned,
        "lifetime_spent": lifetime_spent,
        "reserved_balance": reserved_balance,
        "borrow_unlocked": borrow_unlocked,
        "borrow_unlock_threshold": threshold,
        "progress_percent": progress_percent,
    }


async def record_transaction_idempotent(
    db: AsyncSession,
    *,
    user_id: str,
    transaction_type: str,
    amount: int,
    idempotency_key: str,
    description: str,
    job_id: str | None = None,
    task_id: str | None = None,
) -> tuple[PointsTransaction | None, bool]:
    """Insert a ledger transaction atomically; returns (tx, created_flag)."""
    if amount <= 0:
        return None, False

    existing = await db.execute(
        select(PointsTransaction).where(
            PointsTransaction.idempotency_key == idempotency_key
        )
    )
    found = existing.scalar_one_or_none()
    if found is not None:
        return found, False

    tx = PointsTransaction(
        user_id=user_id,
        job_id=job_id,
        task_id=task_id,
        transaction_type=transaction_type,
        amount=amount,
        idempotency_key=idempotency_key,
        description=description,
    )
    try:
        async with db.begin_nested():
            db.add(tx)
            await db.flush()
        return tx, True
    except IntegrityError:
        existing_after = await db.execute(
            select(PointsTransaction).where(
                PointsTransaction.idempotency_key == idempotency_key
            )
        )
        return existing_after.scalar_one_or_none(), False

