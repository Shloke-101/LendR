"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    """Runtime configuration for the LendR FastAPI service."""

    app_env: str = "development"
    app_name: str = "LendR"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    jwt_secret_key: str = "dev-only-change-me-use-a-long-random-string"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 1440
    node_token_pepper: str = "dev-only-change-node-pepper"
    rate_limit_requests_per_minute: int = 600

    database_url: str = "postgresql+asyncpg://lendr:lendr_dev_password@localhost:5432/lendr"
    redis_url: str = "redis://localhost:6379/0"

    demo_lp_reward_per_task: int = 10
    borrow_unlock_threshold_lp: int = 1000

    # Scheduler tuning
    task_timeout_seconds: int = 120
    node_stale_seconds: int = 20
    max_task_retries: int = 3
    max_concurrent_tasks_per_node: int = 1
    node_reject_cooldown_seconds: int = 15

    model_config = SettingsConfigDict(
        env_file=(str(_ROOT_ENV), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()

