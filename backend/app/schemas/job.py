"""Job, task, quote and workload catalogue schemas."""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.workloads import WORKLOAD_TYPES

Speed = Literal["cheap", "balanced", "fast"]


class JobCreateRequest(BaseModel):
    workload_type: str
    input_params: dict[str, Any] = Field(default_factory=dict)
    target_machine_id: Optional[str] = Field(default=None, max_length=36)
    title: str = Field(default="", max_length=120)
    asset_id: Optional[str] = Field(default=None, max_length=36)
    # Highest machine price multiplier accepted (1.0 = market rate).
    max_rate: float = Field(default=1.0, ge=0.25, le=5.0)
    speed: Speed = "balanced"
    circle_id: Optional[str] = Field(default=None, max_length=36)

    @field_validator("workload_type")
    @classmethod
    def _known(cls, v: str) -> str:
        if v not in WORKLOAD_TYPES:
            raise ValueError(f"Unknown workload type. Choose one of: {', '.join(WORKLOAD_TYPES)}")
        return v


class QuoteOut(BaseModel):
    workload_type: str
    summary: str
    tasks: int
    units: int
    unit: str
    unit_price: float
    max_rate: float
    min_cost: int
    reserved_cost: int
    machines_available: int
    params: dict[str, Any]


class TaskOut(BaseModel):
    id: str
    task_index: int
    status: str
    phase: str
    units: int
    price: int
    machine_public_id: Optional[str]
    input_data: dict[str, Any]
    output_data: Optional[dict[str, Any]]
    retry_count: int
    error_message: Optional[str]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]


class JobOut(BaseModel):
    id: str
    title: str
    workload_type: str
    workload_title: str
    category: str
    status: str
    phase: str
    total_tasks: int
    completed_tasks: int
    input_params: dict[str, Any]
    result_data: Optional[dict[str, Any]]
    error_message: Optional[str]
    credit_cost: int
    credit_spent: int
    unit_price: float
    max_rate: float
    speed: str
    circle_id: Optional[str]
    target_machine_public_id: Optional[str]
    assigned_machines: list[str] = Field(default_factory=list)
    created_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    duration_seconds: Optional[float]


class JobDetailOut(JobOut):
    tasks: list[TaskOut] = Field(default_factory=list)


class OutputFile(BaseModel):
    id: str
    filename: str
    kind: str
    size_bytes: int
    content_type: str
    url: str


class AssetOut(BaseModel):
    id: str
    filename: str
    size_bytes: int
    content_type: str
    sha256: str
    created_at: datetime


class WorkloadOut(BaseModel):
    workload_type: str
    title: str
    category: str
    tagline: str
    description: str
    icon: str
    unit: str
    unit_plural: str
    unit_price: float
    requires: list[str]
    gpu_recommended: bool
    fields: list[dict[str, Any]]
    file_input: Optional[dict[str, Any]]
    verification_method: str
    outputs: str
    use_cases: list[str]
    machines_available: int = 0
    # Kept for older dashboards: price of one task of the default size.
    credits_per_task: int = 0
    default_params: dict[str, Any] = Field(default_factory=dict)
    default_cost: int = 0
