"""Job and Task Pydantic schemas."""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

WorkloadType = Literal["parallel_sum_squares", "cpu_benchmark", "batch_numerical"]
ExecutionMode = Literal["platform_earn", "demo_borrow", "peer_borrow"]


class JobCreateRequest(BaseModel):
    workload_type: WorkloadType
    execution_mode: ExecutionMode = "platform_earn"
    input_params: dict[str, Any] = Field(default_factory=dict)


class TaskOut(BaseModel):
    id: str
    job_id: str
    task_index: int
    assigned_node_id: Optional[str]
    status: str
    input_data: dict[str, Any]
    output_data: Optional[dict[str, Any]]
    retry_count: int
    error_message: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]

    model_config = {"from_attributes": True}


class JobOut(BaseModel):
    id: str
    user_id: str
    workload_type: str
    execution_mode: str
    status: str
    total_tasks: int
    completed_tasks: int
    input_params: dict[str, Any]
    result_data: Optional[dict[str, Any]]
    error_message: Optional[str]
    lp_cost: int
    lp_reward_per_task: int
    created_at: datetime
    completed_at: Optional[datetime]
    assigned_devices: list[str] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class JobDetailOut(JobOut):
    tasks: list[TaskOut] = Field(default_factory=list)


class MarketplaceWorkloadOut(BaseModel):
    workload_type: WorkloadType
    title: str
    description: str
    estimated_lp_cost: int
    demo_lp_reward_per_task: int
    default_params: dict[str, Any]
    verification_method: str

