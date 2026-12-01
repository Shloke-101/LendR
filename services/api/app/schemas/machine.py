"""Machine, worker and marketplace schemas."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class MachineCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60)

    @field_validator("name")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Machine name is required.")
        return v


class SharingUpdate(BaseModel):
    is_sharing: bool


class MachineOut(BaseModel):
    id: str
    name: str
    public_id: str
    status: str
    connected: bool
    is_sharing: bool
    ever_connected: bool
    operating_system: str
    cpu_model: str
    cpu_cores: int
    total_ram: int
    available_ram: int
    cpu_usage: float
    ram_usage: float
    gpu_info: Optional[str]
    worker_version: Optional[str]
    current_workload: Optional[str]
    last_heartbeat: Optional[datetime]
    created_at: datetime
    tasks_completed: int = 0
    credits_earned: int = 0


class MachineWithKey(BaseModel):
    machine: MachineOut
    connect_key: str


class MachineTaskOut(BaseModel):
    task_id: str
    job_id: str
    job_kind: str
    workload_type: str
    status: str
    duration_ms: Optional[float]
    credits_earned: int
    completed_at: Optional[datetime]


class MachineDetailOut(MachineOut):
    recent_tasks: list[MachineTaskOut] = Field(default_factory=list)


class WorkerConnectRequest(BaseModel):
    operating_system: str = Field(min_length=1, max_length=120)
    cpu_model: str = Field(min_length=1, max_length=200)
    cpu_cores: int = Field(ge=1, le=1024)
    total_ram: int = Field(gt=0)
    available_ram: int = Field(ge=0)
    cpu_usage: float = Field(default=0.0, ge=0.0, le=100.0)
    ram_usage: float = Field(default=0.0, ge=0.0, le=100.0)
    gpu_info: Optional[str] = Field(default=None, max_length=255)
    worker_version: Optional[str] = Field(default=None, max_length=32)


class WorkerConnectResponse(BaseModel):
    machine_id: str
    name: str
    is_sharing: bool
    heartbeat_interval_seconds: int
    websocket_path: str


class MarketplaceMachineOut(BaseModel):
    id: str
    public_id: str
    status: str  # online (idle) | busy | offline | paused (detail page only)
    available_now: bool
    operating_system: str
    cpu_model: str
    cpu_cores: int
    available_cores: int
    total_ram: int
    available_ram: int
    cpu_usage: float
    gpu_available: bool
    gpu_info: Optional[str]
    last_heartbeat: Optional[datetime]
    credits_per_task: int
    tasks_completed: int
    is_own: bool = False


class MarketplaceMachineDetail(MarketplaceMachineOut):
    listed: bool  # False when the machine is offline or no longer sharing
    member_since: datetime
