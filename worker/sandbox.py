"""Running external tools (FFmpeg, Blender) for a task.

Two modes:
  docker  the tool runs in the LendR runner container with no network, a read-only
          filesystem, no Linux capabilities, a process limit and only the task's
          scratch folder mounted. Used whenever Docker and the image are available.
  native  the tool runs directly, in the task's scratch folder, with a minimal
          environment and a hard timeout. FFmpeg only ever gets fixed arguments built
          by LendR; Blender runs natively only when the owner opts in.

No command ever comes from the network: tasks carry parameters, never commands.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Optional

from config import WorkerSettings


class ToolError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def settings() -> WorkerSettings:
    return WorkerSettings()


@lru_cache(maxsize=1)
def docker_runner_available() -> bool:
    cfg = settings()
    if cfg.sandbox == "native" or not shutil.which("docker"):
        return False
    try:
        subprocess.run(
            ["docker", "image", "inspect", cfg.runner_image],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=True,
        )
        return True
    except Exception:
        return False


@lru_cache(maxsize=1)
def native_ffmpeg() -> Optional[str]:
    cfg = settings()
    if cfg.ffmpeg_path and Path(cfg.ffmpeg_path).exists():
        return cfg.ffmpeg_path
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


@lru_cache(maxsize=1)
def native_blender() -> Optional[str]:
    cfg = settings()
    if not cfg.allow_native_blender:
        return None
    if cfg.blender_path and Path(cfg.blender_path).exists():
        return cfg.blender_path
    return shutil.which("blender")


def tool_available(tool: str) -> bool:
    if settings().sandbox == "docker":
        return docker_runner_available()
    if tool == "ffmpeg":
        return docker_runner_available() or native_ffmpeg() is not None
    if tool == "blender":
        return docker_runner_available() or native_blender() is not None
    return False


@lru_cache(maxsize=1)
def has_nvidia_gpu() -> bool:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return False
    try:
        out = subprocess.run([smi, "-L"], capture_output=True, text=True, timeout=5)
        return out.returncode == 0 and "GPU" in out.stdout
    except Exception:
        return False


def run_tool(
    tool: str,
    args: list[str],
    workdir: Path,
    *,
    timeout: int,
    gpu: bool = False,
) -> subprocess.CompletedProcess:
    """Run ``tool args`` with ``workdir`` as the current directory. All paths in
    ``args`` must be relative to ``workdir`` so they work in both modes."""
    cfg = settings()
    use_docker = cfg.sandbox == "docker" or (cfg.sandbox == "auto" and docker_runner_available())
    if use_docker:
        if not docker_runner_available():
            raise ToolError(f"The LendR runner image {cfg.runner_image} is not available.")
        cmd = [
            "docker", "run", "--rm", "--network", "none", "--read-only",
            "--tmpfs", "/tmp:rw,size=2g", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges", "--pids-limit", "512",
            "--user", "10002:10002", "-e", "HOME=/tmp",
            "-v", f"{workdir.resolve()}:/work", "-w", "/work",
        ]
        if gpu and has_nvidia_gpu():
            cmd += ["--gpus", "all"]
        cmd += [cfg.runner_image, tool, *args]
    else:
        exe = native_ffmpeg() if tool == "ffmpeg" else native_blender() if tool == "blender" else None
        if exe is None:
            raise ToolError(f"{tool} is not available on this machine.")
        cmd = [exe, *args]
    env = {k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG"}}
    try:
        result = subprocess.run(
            cmd, cwd=workdir, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise ToolError(f"{tool} took longer than {timeout}s and was stopped.")
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "").strip().splitlines()[-6:]
        raise ToolError(f"{tool} failed (exit {result.returncode}): " + " | ".join(tail)[:800])
    return result
