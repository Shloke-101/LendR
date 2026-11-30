"""Configuration for the LendR worker agent."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class WorkerSettings(BaseSettings):
    api_url: str = "http://localhost:8000"
    ws_url: str = "ws://localhost:8000"
    worker_name: str = "local-worker-1"
    max_cpu_percent: int = 80
    max_ram_percent: int = 90
    heartbeat_interval_seconds: int = 5

    @property
    def heartbeat_interval(self) -> int:
        return self.heartbeat_interval_seconds

    model_config = SettingsConfigDict(
        env_prefix="LENDR_",
        env_file=(str(_ROOT_ENV), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

