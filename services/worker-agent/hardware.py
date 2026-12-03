"""Hardware detection and resource guardrail checks using psutil."""

import os
import platform
import shutil
import socket
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

import psutil


@dataclass
class HardwareSnapshot:
    device_name: str
    operating_system: str
    cpu_model: str
    cpu_cores: int
    total_ram: int
    available_ram: int
    cpu_usage: float
    ram_usage: float
    gpu_info: Optional[str] = None
    capabilities: Optional[list[str]] = None

    def to_connect_payload(self) -> dict:
        return {
            "capabilities": self.capabilities or ["python"],
            "operating_system": self.operating_system,
            "cpu_model": self.cpu_model,
            "cpu_cores": self.cpu_cores,
            "total_ram": self.total_ram,
            "available_ram": self.available_ram,
            "cpu_usage": self.cpu_usage,
            "ram_usage": self.ram_usage,
            "gpu_info": self.gpu_info,
        }

    def to_heartbeat_payload(self, current_workload: Optional[str] = None) -> dict:
        return {
            "type": "heartbeat",
            "available_ram": self.available_ram,
            "cpu_usage": self.cpu_usage,
            "ram_usage": self.ram_usage,
            "current_workload": current_workload,
        }


@lru_cache(maxsize=1)
def detect_cpu_model() -> str:
    """Best-effort CPU model name detection without external tools."""
    proc = platform.processor()
    if platform.system() == "Linux" and os.path.exists("/proc/cpuinfo"):
        try:
            with open("/proc/cpuinfo", "r", encoding="utf-8") as fh:
                for line in fh:
                    if "model name" in line:
                        return line.split(":", 1)[1].strip()
        except OSError:
            pass
    elif platform.system() == "Windows":
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            )
            value, _ = winreg.QueryValueEx(key, "ProcessorNameString")
            winreg.CloseKey(key)
            if value:
                return str(value).strip()
        except OSError:
            pass
    return proc.strip() or f"{platform.machine()} CPU"


@lru_cache(maxsize=1)
def detect_gpu_info_optional() -> Optional[str]:
    """GPU name shown in the marketplace. Blender and Whisper use it when present."""
    nvidia_smi = shutil.which("nvidia-smi")
    if not nvidia_smi:
        return None
    try:
        out = subprocess.check_output(
            [nvidia_smi, "--query-gpu=name", "--format=csv,noheader"],
            timeout=2,
            text=True,
        ).strip()
        return out.splitlines()[0].strip() if out else None
    except Exception:
        return None


@lru_cache(maxsize=1)
def detect_capabilities() -> list[str]:
    """What this machine can run. The coordinator only sends tasks whose required
    capabilities are all present."""
    import importlib.util

    import sandbox

    caps = {"python"}
    for module, cap in (("numpy", "numpy"), ("PIL", "pillow"), ("faster_whisper", "whisper")):
        if importlib.util.find_spec(module) is not None:
            caps.add(cap)
    if sandbox.tool_available("ffmpeg"):
        caps.add("ffmpeg")
    if sandbox.tool_available("blender"):
        caps.add("blender")
    if sandbox.has_nvidia_gpu():
        caps.add("gpu")
    if sandbox.docker_runner_available():
        caps.add("docker")
    if "whisper" in caps and "ffmpeg" not in caps:
        caps.discard("whisper")
    return sorted(caps)


def collect_hardware_snapshot(worker_name: Optional[str] = None) -> HardwareSnapshot:
    """Capture live CPU, RAM, and OS hardware specifications."""
    vm = psutil.virtual_memory()
    cpu_usage = float(psutil.cpu_percent(interval=0.1))
    cpu_cores = psutil.cpu_count(logical=True) or os.cpu_count() or 1

    return HardwareSnapshot(
        device_name=worker_name or socket.gethostname(),
        operating_system=f"{platform.system()} {platform.release()}",
        cpu_model=detect_cpu_model(),
        cpu_cores=int(cpu_cores),
        total_ram=int(vm.total),
        available_ram=int(vm.available),
        cpu_usage=round(cpu_usage, 1),
        ram_usage=round(float(vm.percent), 1),
        gpu_info=detect_gpu_info_optional(),
        capabilities=detect_capabilities(),
    )


def check_resource_limits(
    max_cpu_percent: int,
    max_ram_percent: int,
    *,
    battery_restrictions: bool = True,
) -> tuple[bool, str]:
    """Verify node is within configured CPU, RAM, and optional battery guardrails."""
    vm = psutil.virtual_memory()
    cpu_now = float(psutil.cpu_percent(interval=0.05))
    if cpu_now > max_cpu_percent:
        return False, f"CPU usage {cpu_now:.1f}% exceeds configured limit {max_cpu_percent}%."
    if vm.percent > max_ram_percent:
        return False, f"RAM usage {vm.percent:.1f}% exceeds configured limit {max_ram_percent}%."

    if battery_restrictions and hasattr(psutil, "sensors_battery"):
        try:
            batt = psutil.sensors_battery()
            if batt is not None and not batt.power_plugged and batt.percent < 25:
                return False, f"On battery ({batt.percent:.0f}% < 25%) with battery restriction active."
        except Exception:
            pass

    return True, "ok"

