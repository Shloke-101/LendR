"""Workload registry: every job type the marketplace offers."""

from app.workloads.base import (
    Field,
    FileInput,
    JobView,
    Plan,
    PlanError,
    Step,
    TaskRecord,
    TaskSpec,
    VerificationError,
    Workload,
    task_price,
)
from app.workloads.blender import BlenderRender
from app.workloads.image_batch import ImageBatch
from app.workloads.math_jobs import BatchNumerical, CpuBenchmark, SumSquares
from app.workloads.ml_jobs import MLDistributed, MLSweep
from app.workloads.transcribe import AudioTranscribe
from app.workloads.video import VideoTranscode

_ALL: list[Workload] = [
    VideoTranscode(),
    BlenderRender(),
    ImageBatch(),
    AudioTranscribe(),
    MLSweep(),
    MLDistributed(),
    SumSquares(),
    CpuBenchmark(),
    BatchNumerical(),
]

REGISTRY: dict[str, Workload] = {w.id: w for w in _ALL}
WORKLOAD_TYPES: tuple[str, ...] = tuple(REGISTRY)


def get_workload(workload_type: str) -> Workload:
    try:
        return REGISTRY[workload_type]
    except KeyError:
        raise PlanError(f"Unknown workload type: {workload_type}")


def workload_title(workload_type: str) -> str:
    w = REGISTRY.get(workload_type)
    return w.title if w else workload_type


__all__ = [
    "Field", "FileInput", "JobView", "Plan", "PlanError", "Step", "TaskRecord", "TaskSpec",
    "VerificationError", "Workload", "task_price", "REGISTRY", "WORKLOAD_TYPES",
    "get_workload", "workload_title",
]
