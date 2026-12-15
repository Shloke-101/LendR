"""Application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

_HERE = Path(__file__).resolve()
# Repository-root .env when running from a checkout; absent inside containers.
_ROOT_ENV = _HERE.parents[3] / ".env" if len(_HERE.parents) > 3 else Path(".env")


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
    # In development only: if the database was created by an older LendR schema,
    # drop and recreate it on startup instead of refusing to start.
    db_reset_on_schema_change: bool = True

    # ---- Credit economy (all values are whole credits) ----
    # Lifetime credits a user must EARN before borrowing unlocks (permanent once reached).
    borrow_unlock_threshold: int = 1000
    # Credits paid to a machine owner for each verified network contribution task.
    platform_reward_per_task: int = 50
    # Most platform-funded contribution credits one user can earn in any rolling
    # 24 hours, across all their machines (0 = no cap). Credits paid by borrowers
    # are not capped: they are transfers between members, not new credits.
    platform_daily_earn_cap: int = 1000
    # Credits a borrower pays per task (chunk) of a submitted job. Paid to the lender.
    borrow_credits_per_task: int = 10

    # ---- Network contribution tasks (platform-funded, bootstraps the economy) ----
    platform_tasks_enabled: bool = True
    platform_task_interval_seconds: int = 5
    platform_task_span: int = 1_500_000

    # ---- File storage (job inputs, task outputs, results) ----
    storage_dir: str = "./data/storage"
    max_upload_mb: int = 2048
    # Lifetime of signed download/upload URLs handed to workers and browsers.
    file_url_ttl_seconds: int = 6 * 3600

    # ---- Rentals ----
    max_rental_hours: int = 72

    # ---- Scheduler tuning ----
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
