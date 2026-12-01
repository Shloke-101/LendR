"""Job and task schemas."""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

WorkloadType = Literal["parallel_sum_squares", "cpu_benchmark", "batch_numerical"]


class JobCreateRequest(BaseModel):
    workload_type: WorkloadType
    input_params: dict[str, Any] = Field(default_factory=dict)
    target_machine_id: Optional[str] = Field(default=None, max_length=36)


class TaskOut(BaseModel):
    id: str
    task_index: int
    status: str
    machine_public_id: Optional[str]
    input_data: dict[str, Any]
    output_data: Optional[dict[str, Any]]
    retry_count: int
    error_message: Optional[str]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]


class JobOut(BaseModel):
    id: str
    workload_type: str
    workload_title: str
    status: str
    total_tasks: int
    completed_tasks: int
    input_params: dict[str, Any]
    result_data: Optional[dict[str, Any]]
    error_message: Optional[str]
    credit_cost: int
    target_machine_public_id: Optional[str]
    assigned_machines: list[str] = Field(default_factory=list)
    created_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    duration_seconds: Optional[float]


class JobDetailOut(JobOut):
    tasks: list[TaskOut] = Field(default_factory=list)


class WorkloadOut(BaseModel):
    workload_type: WorkloadType
    title: str
    description: str
    default_params: dict[str, Any]
    verification_method: str
    credits_per_task: int
    default_cost: int
