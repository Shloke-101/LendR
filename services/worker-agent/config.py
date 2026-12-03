"""Configuration for the LendR worker agent (LENDR_* environment variables)."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

_HERE = Path(__file__).resolve()
# Repository-root .env when running from a checkout; absent inside containers.
_ROOT_ENV = _HERE.parents[2] / ".env" if len(_HERE.parents) > 2 else Path(".env")


class WorkerSettings(BaseSettings):
    api_url: str = "http://localhost:8000"
    ws_url: str = ""  # derived from api_url when empty
    max_cpu_percent: int = 90
    max_ram_percent: int = 90
    # How tools such as Blender and FFmpeg run: "auto" uses the LendR runner
    # container when Docker and the image are available, otherwise the tool on this
    # machine; "docker" requires the container; "native" never uses Docker.
    sandbox: str = "auto"
    runner_image: str = "lendr/runner:latest"
    # Blender runs untrusted .blend files. Natively (outside the container) it is
    # only offered when the owner opts in.
    allow_native_blender: bool = False
    blender_path: str = ""
    ffmpeg_path: str = ""
    work_dir: str = ""  # scratch space for task files (default: system temp)

    model_config = SettingsConfigDict(
        env_prefix="LENDR_",
        env_file=(str(_ROOT_ENV), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )
