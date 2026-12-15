"""Device tiers: how much a machine's owner may charge, based on its hardware.

A machine scores points for CPU threads, memory and an NVIDIA GPU (as reported by
its worker). The score picks a tier, and the tier caps the listing:

  tier          score  max price (x market rate)  max hourly rental
  Basic         0-1    1.0x                         60 credits/h
  Standard      2-3    1.5x                        150 credits/h
  Performance   4-5    2.25x                       400 credits/h
  High-end      6+     3.0x                      1,000 credits/h

So a low-spec laptop can't list itself at Priority prices, while a GPU workstation
can. A machine that has never connected has no hardware yet and counts as Basic.
Caps are enforced when the owner saves a listing and again whenever the worker
reports its hardware, so a listing is lowered if the machine is downgraded.
"""

from dataclasses import dataclass
from typing import Optional

GIB = 1024**3


@dataclass(frozen=True)
class DeviceTier:
    id: str
    label: str
    min_score: int
    max_rate_multiplier: float
    max_hourly_rate: int


TIERS: tuple[DeviceTier, ...] = (
    DeviceTier("basic", "Basic", 0, 1.0, 60),
    DeviceTier("standard", "Standard", 2, 1.5, 150),
    DeviceTier("performance", "Performance", 4, 2.25, 400),
    DeviceTier("high_end", "High-end", 6, 3.0, 1000),
)

# Points for logical CPU threads and RAM. RAM thresholds sit a little under the
# marketing sizes because machines report usable memory (16 GB shows as ~15.8 GiB).
_THREAD_STEPS = ((16, 3), (8, 2), (4, 1))
_RAM_STEPS = ((30 * GIB, 3), (15 * GIB, 2), (7.5 * GIB, 1))
GPU_POINTS = 2


def device_score(cpu_threads: int, total_ram: int, has_gpu: bool) -> int:
    threads = next((pts for floor, pts in _THREAD_STEPS if cpu_threads >= floor), 0)
    ram = next((pts for floor, pts in _RAM_STEPS if total_ram >= floor), 0)
    return threads + ram + (GPU_POINTS if has_gpu else 0)


def tier_for(cpu_threads: int, total_ram: int, has_gpu: bool) -> DeviceTier:
    score = device_score(cpu_threads, total_ram, has_gpu)
    return next(t for t in reversed(TIERS) if score >= t.min_score)


def node_has_gpu(capabilities: Optional[list], gpu_info: Optional[str]) -> bool:
    return "gpu" in (capabilities or []) or bool(gpu_info)


def node_tier(node) -> DeviceTier:
    """Tier of a Node from the hardware its worker last reported."""
    return tier_for(
        int(node.cpu_cores or 0),
        int(node.total_ram or 0),
        node_has_gpu(node.capabilities, node.gpu_info),
    )


def describe(node) -> str:
    """Short hardware summary used in error messages, e.g. '4 threads, 8 GB RAM, no GPU'."""
    ram_gb = round((node.total_ram or 0) / GIB)
    gpu = "GPU" if node_has_gpu(node.capabilities, node.gpu_info) else "no GPU"
    return f"{node.cpu_cores or 0} threads, {ram_gb} GB RAM, {gpu}"


def clamp_listing(node) -> bool:
    """Lower the listing to the machine's tier caps. Returns True if anything changed."""
    tier = node_tier(node)
    changed = False
    if node.rate_multiplier > tier.max_rate_multiplier + 1e-9:
        node.rate_multiplier = tier.max_rate_multiplier
        changed = True
    if node.hourly_rate is not None and node.hourly_rate > tier.max_hourly_rate:
        node.hourly_rate = tier.max_hourly_rate
        changed = True
    return changed
