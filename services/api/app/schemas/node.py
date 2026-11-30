"""Worker node schemas."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class NodeRegisterRequest(BaseModel):
    device_name: str = Field(min_length=1, max_length=120)
    operating_system: str = Field(min_length=1, max_length=120)
    cpu_model: str = Field(min_length=1, max_length=200)
    cpu_cores: int = Field(ge=1, le=1024)
    total_ram: int = Field(gt=0)
    available_ram: int = Field(ge=0)
    cpu_usage: float = Field(default=0.0, ge=0.0, le=100.0)
    ram_usage: float = Field(default=0.0, ge=0.0, le=100.0)
    gpu_info: Optional[str] = Field(default=None, max_length=255)


class NodeHeartbeatRequest(BaseModel):
    node_id: str
    available_ram: int = Field(ge=0)
    cpu_usage: float = Field(ge=0.0, le=100.0)
    ram_usage: float = Field(ge=0.0, le=100.0)
    current_workload: Optional[str] = Field(default=None, max_length=120)
    status: Optional[str] = Field(default="online")


class NodeDisconnectRequest(BaseModel):
    node_id: str


class NodeLendingToggleRequest(BaseModel):
    is_lending: bool


class NodeOut(BaseModel):
    id: str
    user_id: str
    device_name: str
    operating_system: str
    cpu_model: str
    cpu_cores: int
    total_ram: int
    available_ram: int
    cpu_usage: float
    ram_usage: float
    gpu_info: Optional[str]
    status: str
    is_lending: bool
    current_workload: Optional[str]
    last_heartbeat: Optional[datetime]
    created_at: datetime

    model_config = {"from_attributes": True}


class NodeRegisterResponse(BaseModel):
    node: NodeOut
    node_token: str

