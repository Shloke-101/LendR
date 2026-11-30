"""LendR Points schemas."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class PointsBalanceOut(BaseModel):
    spendable_balance: int
    lifetime_earned: int
    lifetime_spent: int
    reserved_balance: int
    borrow_unlocked: bool
    borrow_unlock_threshold: int
    progress_percent: float


class PointsTransactionOut(BaseModel):
    id: str
    user_id: str
    job_id: Optional[str]
    task_id: Optional[str]
    transaction_type: str
    amount: int
    idempotency_key: str
    description: str
    created_at: datetime

    model_config = {"from_attributes": True}


class PointsProgressOut(BaseModel):
    lifetime_earned: int
    borrow_unlock_threshold: int
    remaining_lp: int
    progress_percent: float
    borrow_unlocked: bool

