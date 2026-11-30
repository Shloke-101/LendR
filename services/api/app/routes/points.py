"""LendR Points balance, transaction history, and borrowing unlock progress routes."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.points import PointsTransaction
from app.models.user import User
from app.schemas.points import (
    PointsBalanceOut,
    PointsProgressOut,
    PointsTransactionOut,
)
from app.services.points_service import compute_points_summary
from app.services.security import get_current_user

router = APIRouter(prefix="/api/v1/points", tags=["Points"])


@router.get("/balance", response_model=PointsBalanceOut)
async def get_points_balance(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return spendable, lifetime earned, lifetime spent, and reserved LP balances."""
    return await compute_points_summary(db, current_user.id)


@router.get("/history", response_model=list[PointsTransactionOut])
async def get_points_history(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return auditable LP ledger transactions for the authenticated user."""
    res = await db.execute(
        select(PointsTransaction)
        .where(PointsTransaction.user_id == current_user.id)
        .order_by(PointsTransaction.created_at.desc())
    )
    return list(res.scalars().all())


@router.get("/progress", response_model=PointsProgressOut)
async def get_points_progress(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return progress towards the 1,000 lifetime LP borrowing unlock threshold."""
    summary = await compute_points_summary(db, current_user.id)
    remaining = max(0, summary["borrow_unlock_threshold"] - summary["lifetime_earned"])
    return PointsProgressOut(
        lifetime_earned=summary["lifetime_earned"],
        borrow_unlock_threshold=summary["borrow_unlock_threshold"],
        remaining_lp=remaining,
        progress_percent=summary["progress_percent"],
        borrow_unlocked=summary["borrow_unlocked"],
    )

