"""Credit schemas."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class CreditSummaryOut(BaseModel):
    available: int
    reserved: int
    lifetime_earned: int
    lifetime_spent: int
    unlock_threshold: int
    remaining_to_unlock: int
    progress_percent: float
    borrow_unlocked: bool
    borrow_unlocked_at: Optional[datetime]
    platform_reward_per_task: int
    borrow_credits_per_task: int
    # Platform-funded contribution credits earned in the last 24 hours, and the cap
    # (0 = no cap).
    contribution_earned_today: int = 0
    contribution_daily_cap: int = 0


class CreditTransactionOut(BaseModel):
    id: str
    type: str
    amount: int
    available_change: int
    available_after: int
    reserved_after: int
    description: str
    job_id: Optional[str]
    machine_name: Optional[str]
    created_at: datetime


class CreditTransactionPage(BaseModel):
    items: list[CreditTransactionOut]
    total: int
    limit: int
    offset: int


class DailyCreditsOut(BaseModel):
    date: str
    earned: int
    spent: int
