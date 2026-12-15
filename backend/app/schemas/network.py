"""Network-wide statistics and notifications."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class RecentJobOut(BaseModel):
    id: str
    kind: str  # platform | borrow
    workload_title: str
    machines: list[str]
    tasks: int
    duration_seconds: Optional[float]
    completed_at: Optional[datetime]


class NetworkStatsOut(BaseModel):
    connected_machines: int
    sharing_machines: int
    available_machines: int
    available_cores: int
    available_ram: int
    active_tasks: int
    active_jobs: int
    completed_jobs_24h: int
    total_users: int
    recent_completed: list[RecentJobOut]


class NotificationOut(BaseModel):
    id: str
    kind: str
    title: str
    body: str
    link: str
    read: bool
    created_at: datetime

    model_config = {"from_attributes": True}
