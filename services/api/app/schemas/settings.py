"""Settings and Dashboard summary schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SettingsUpdate(BaseModel):
    max_cpu_percent: int = Field(ge=10, le=100)
    max_ram_percent: int = Field(ge=10, le=95)
    idle_only_mode: bool
    start_automatically: bool
    battery_restrictions: bool
    temperature_restrictions: bool


class SettingsOut(SettingsUpdate):
    user_id: str
    updated_at: datetime

    model_config = {"from_attributes": True}


class ActivityPoint(BaseModel):
    label: str
    lp_earned: int
    tasks_completed: int


class DashboardSummaryOut(BaseModel):
    spendable_balance: int
    lifetime_earned: int
    lifetime_spent: int
    reserved_balance: int
    borrow_unlocked: bool
    borrow_unlock_threshold: int
    connected_devices: int
    total_devices: int
    total_compute_tasks: int
    active_jobs: int
    completed_jobs: int
    demo_reward_rate_per_task: int
    activity_series: list[ActivityPoint]
    recent_activity: list[dict[str, Any]]

