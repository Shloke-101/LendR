"""The workload plugin interface.

Every job type on LendR is a Workload with five parts:

  manifest  name, category, price per unit, the capabilities a machine needs, the
            form fields and input file the dashboard shows
  plan      validate the submission and split it into the first tasks (runs on the
            coordinator, in a worker thread, with a scratch directory)
  run       executed by the worker agent on a lender's machine (services/worker-agent)
  advance   called each time every open task of the job has finished: verify the
            outputs, then either return more tasks (the next phase: a merge, a
            verification copy, the next training round) or the final result
  merge     part of advance: combine outputs into the result files

Tasks reference files by name in ``input["assets"]``. A reference is one of:
  "input"        the file the submitter uploaded with the job
  "file:<key>"   a file this plan/step created (returned in ``files``)
  "asset:<id>"   an existing stored file (e.g. a previous task's output)
The coordinator stores new files and rewrites every reference to an asset id.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


class PlanError(ValueError):
    """The submission is invalid; the message is shown to the user."""


class VerificationError(ValueError):
    """Outputs failed verification. ``bad_task_ids`` are penalised (reputation) and unpaid."""

    def __init__(self, message: str, bad_task_ids: Optional[list[str]] = None) -> None:
        super().__init__(message)
        self.bad_task_ids = bad_task_ids or []


@dataclass
class Field:
    name: str
    label: str
    type: str  # int | float | select | bool | text
    default: Any = None
    min: Optional[float] = None
    max: Optional[float] = None
    step: Optional[float] = None
    options: Optional[list[dict[str, str]]] = None
    help: str = ""
    advanced: bool = False

    def manifest(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class FileInput:
    label: str
    accept: list[str]
    help: str = ""
    # The browser reads the media duration and sends it as params.duration_seconds.
    needs_duration: bool = False


@dataclass
class TaskSpec:
    input: dict[str, Any]
    units: int = 1
    phase: str = "main"
    requires: Optional[list[str]] = None
    timeout: Optional[int] = None
    exclude_user_id: Optional[str] = None


@dataclass
class Plan:
    params: dict[str, Any]
    tasks: list[TaskSpec]
    # Units of tasks later phases will add, so the reservation covers them.
    future_units: list[int] = field(default_factory=list)
    files: dict[str, tuple[Path, str]] = field(default_factory=dict)
    state: dict[str, Any] = field(default_factory=dict)
    summary: str = ""


@dataclass
class TaskRecord:
    id: str
    index: int
    phase: str
    input: dict[str, Any]
    output: dict[str, Any]
    node_id: Optional[str]
    node_user_id: Optional[str]
    inputs: dict[str, Path] = field(default_factory=dict)
    files: dict[str, Path] = field(default_factory=dict)
    file_ids: dict[str, str] = field(default_factory=dict)


@dataclass
class JobView:
    id: str
    user_id: Optional[str]
    params: dict[str, Any]
    state: dict[str, Any]
    records: list[TaskRecord]
    input_path: Optional[Path]
    input_filename: str
    paths: dict[str, Path] = field(default_factory=dict)

    def path(self, ref: str) -> Path:
        """Local path of an ``asset:<id>`` reference kept in the job state."""
        if not ref.startswith("asset:") or ref[6:] not in self.paths:
            raise VerificationError(f"Missing stored file {ref}.")
        return self.paths[ref[6:]]

    def in_phase(self, phase: str) -> list[TaskRecord]:
        return [r for r in self.records if r.phase == phase]


@dataclass
class Step:
    tasks: list[TaskSpec] = field(default_factory=list)
    phase: str = ""
    state: Optional[dict[str, Any]] = None
    files: dict[str, tuple[Path, str]] = field(default_factory=dict)
    # Final step: the result, files to store as results/previews, and existing
    # assets (task outputs) to promote to results/previews.
    result: Optional[dict[str, Any]] = None
    result_files: list[tuple[Path, str, str]] = field(default_factory=list)
    result_asset_ids: list[tuple[str, str]] = field(default_factory=list)
    # Tasks whose output was rejected but the job continues: not paid, penalised.
    unpaid_task_ids: list[str] = field(default_factory=list)


def task_price(units: int, unit_price: float, multiplier: float) -> int:
    """Credits for one task. Monotonic in ``multiplier``, so pricing every task at
    the submitter's maximum rate always covers what the chosen machines charge."""
    return max(1, math.ceil(units * unit_price * multiplier - 1e-9))


def parse_fields(fields: list[Field], raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in fields:
        value = raw.get(f.name, f.default)
        if value is None or value == "":
            value = f.default
        try:
            if f.type == "int":
                value = int(float(value))
            elif f.type == "float":
                value = float(value)
            elif f.type == "bool":
                value = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes", "on")
            else:
                value = str(value).strip()
        except (TypeError, ValueError):
            raise PlanError(f"{f.label}: invalid value.")
        if f.type in ("int", "float"):
            if not math.isfinite(value):
                raise PlanError(f"{f.label}: invalid value.")
            if f.min is not None and value < f.min:
                raise PlanError(f"{f.label} must be at least {f.min:g}.")
            if f.max is not None and value > f.max:
                raise PlanError(f"{f.label} must be at most {f.max:g}.")
        if f.type == "select" and f.options and value not in {o["value"] for o in f.options}:
            raise PlanError(f"{f.label}: choose one of the listed options.")
        if f.type == "text" and len(value) > 500:
            raise PlanError(f"{f.label} is too long.")
        out[f.name] = value
    return out


class Workload:
    id: str = ""
    title: str = ""
    category: str = ""
    tagline: str = ""
    description: str = ""
    icon: str = "cpu"
    unit: str = "task"
    unit_plural: str = "tasks"
    unit_price: float = 1.0
    requires: list[str] = ["python"]
    gpu_recommended: bool = False
    fields: list[Field] = []
    file_input: Optional[FileInput] = None
    verification: str = ""
    outputs: str = ""
    use_cases: list[str] = []
    # Built-in benchmark workloads also used for platform contribution tasks.
    listed: bool = True

    def price_per_unit(self) -> float:
        return self.unit_price

    def plan(
        self,
        params: dict[str, Any],
        input_path: Optional[Path],
        input_filename: str,
        workdir: Path,
    ) -> Plan:
        raise NotImplementedError

    def advance(self, view: JobView, workdir: Path) -> Step:
        raise NotImplementedError

    def manifest(self) -> dict[str, Any]:
        fi = self.file_input
        return {
            "workload_type": self.id,
            "title": self.title,
            "category": self.category,
            "tagline": self.tagline,
            "description": self.description,
            "icon": self.icon,
            "unit": self.unit,
            "unit_plural": self.unit_plural,
            "unit_price": self.price_per_unit(),
            "requires": self.requires,
            "gpu_recommended": self.gpu_recommended,
            "fields": [f.manifest() for f in self.fields],
            "file_input": fi.__dict__ if fi else None,
            "verification_method": self.verification,
            "outputs": self.outputs,
            "use_cases": self.use_cases,
        }
