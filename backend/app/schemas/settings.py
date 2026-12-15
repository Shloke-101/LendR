"""Worker resource-limit settings schemas."""

from datetime import datetime

from pydantic import BaseModel, Field


class SettingsUpdate(BaseModel):
    max_cpu_percent: int = Field(ge=10, le=100)
    max_ram_percent: int = Field(ge=10, le=95)
    battery_restrictions: bool


class SettingsOut(SettingsUpdate):
    updated_at: datetime

    model_config = {"from_attributes": True}
