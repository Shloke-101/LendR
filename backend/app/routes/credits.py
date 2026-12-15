"""Credits: balance summary, transaction history and a daily earnings series.

Read-only. There is deliberately no endpoint that lets a user change a balance;
balances move only through job settlement in the scheduler.
"""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models.credits import CreditTransaction
from app.models.job import Job
from app.models.node import Node
from app.models.user import User
from app.schemas.credits import (
    CreditSummaryOut,
    CreditTransactionOut,
    CreditTransactionPage,
    DailyCreditsOut,
)
from app.services.credits import contribution_earned, get_account, summarize
from app.services.security import get_current_user

router = APIRouter(prefix="/api/v1/credits", tags=["Credits"])

_AVAILABLE_SIGN = {"earn": 1, "reserve": -1, "spend": 0, "refund": 1}


@router.get("/summary", response_model=CreditSummaryOut)
async def credit_summary(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    account = await get_account(db, current_user.id)
    earned_today = (await contribution_earned(db, {current_user.id}))[current_user.id]
    await db.commit()
    cfg = get_settings()
    return CreditSummaryOut(
        **summarize(account, current_user),
        platform_reward_per_task=cfg.platform_reward_per_task,
        borrow_credits_per_task=cfg.borrow_credits_per_task,
        contribution_earned_today=earned_today,
        contribution_daily_cap=max(0, cfg.platform_daily_earn_cap),
    )


@router.get("/transactions", response_model=CreditTransactionPage)
async def credit_transactions(
    type: Optional[Literal["earn", "reserve", "spend", "refund"]] = None,
    limit: int = Query(25, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    base = select(CreditTransaction).where(CreditTransaction.user_id == current_user.id)
    count_stmt = select(func.count(CreditTransaction.id)).where(
        CreditTransaction.user_id == current_user.id
    )
    if type:
        base = base.where(CreditTransaction.type == type)
        count_stmt = count_stmt.where(CreditTransaction.type == type)
    total = (await db.execute(count_stmt)).scalar_one()
    rows = list(
        (
            await db.execute(
                base.order_by(CreditTransaction.created_at.desc(), CreditTransaction.id.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars()
    )
    node_ids = {r.node_id for r in rows if r.node_id}
    job_ids = {r.job_id for r in rows if r.job_id}
    own_jobs: set[str] = set()
    if job_ids:
        own_jobs = {
            jid
            for (jid,) in (
                await db.execute(select(Job.id).where(Job.id.in_(job_ids), Job.user_id == current_user.id))
            ).all()
        }
    names: dict[str, str] = {}
    if node_ids:
        for n in (await db.execute(select(Node).where(Node.id.in_(node_ids)))).scalars():
            names[n.id] = n.device_name
    items = [
        CreditTransactionOut(
            id=r.id,
            type=r.type,
            amount=r.amount,
            available_change=_AVAILABLE_SIGN[r.type] * r.amount,
            available_after=r.available_after,
            reserved_after=r.reserved_after,
            description=r.description,
            # Link only jobs the viewer submitted; earnings come from other people's
            # jobs or platform tasks, which the viewer cannot open.
            job_id=r.job_id if r.job_id in own_jobs else None,
            machine_name=names.get(r.node_id or ""),
            created_at=r.created_at,
        )
        for r in rows
    ]
    return CreditTransactionPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/daily", response_model=list[DailyCreditsOut])
async def daily_credits(
    days: int = Query(14, ge=1, le=90),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Credits earned and spent per UTC day (zero-filled)."""
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=days - 1)
    rows = (
        await db.execute(
            select(CreditTransaction.type, CreditTransaction.amount, CreditTransaction.created_at).where(
                CreditTransaction.user_id == current_user.id,
                CreditTransaction.type.in_(["earn", "spend"]),
                CreditTransaction.created_at >= datetime.combine(start, datetime.min.time(), timezone.utc),
            )
        )
    ).all()
    earned: dict[str, int] = defaultdict(int)
    spent: dict[str, int] = defaultdict(int)
    for kind, amount, created in rows:
        key = created.date().isoformat()
        (earned if kind == "earn" else spent)[key] += amount
    out = []
    for i in range(days):
        key = (start + timedelta(days=i)).isoformat()
        out.append(DailyCreditsOut(date=key, earned=earned[key], spent=spent[key]))
    return out
