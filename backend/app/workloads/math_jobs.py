"""The original built-in workloads (exactly verifiable maths and benchmarks).

They also power platform contribution tasks, which let new members earn credits.
Task inputs keep the format the worker's executor has always used.
"""

from pathlib import Path
from typing import Any, Optional

from fastapi import HTTPException

from app.config import get_settings
from app.services.workloads import build_task_payloads, verify_and_aggregate_job
from app.workloads.base import Field, JobView, Plan, PlanError, Step, TaskSpec, VerificationError, Workload


class _MathWorkload(Workload):
    category = "Benchmarks & maths"
    requires = ["python"]
    unit = "task"
    unit_plural = "tasks"
    icon = "sigma"
    outputs = "A number, checked."

    def price_per_unit(self) -> float:
        return float(get_settings().borrow_credits_per_task)

    def plan(self, params: dict[str, Any], input_path: Optional[Path], input_filename: str, workdir: Path) -> Plan:
        try:
            normalized, task_inputs = build_task_payloads(self.id, params)
        except HTTPException as exc:
            raise PlanError(str(exc.detail))
        return Plan(
            params=normalized,
            tasks=[TaskSpec(input=t, units=1, phase="main", requires=["python"]) for t in task_inputs],
            summary=f"{len(task_inputs)} tasks",
        )

    def advance(self, view: JobView, workdir: Path) -> Step:
        try:
            result = verify_and_aggregate_job(
                self.id, view.params, [(r.input, r.output) for r in view.records]
            )
        except ValueError as exc:
            raise VerificationError(str(exc))
        return Step(result=result)


class SumSquares(_MathWorkload):
    id = "parallel_sum_squares"
    title = "Maths test"
    tagline = "Adds up squares over a range. Good for testing."
    description = (
        "Adds up the squares of every number in a range, split into chunks. Each chunk is "
        "checked exactly."
    )
    verification = "Every chunk is checked with a formula"
    fields = [
        Field("start", "Range start", "int", 1, min=0),
        Field("end", "Range end", "int", 2_000_000, min=1),
        Field("chunks", "Tasks", "int", 4, min=1, max=64),
    ]


class CpuBenchmark(_MathWorkload):
    id = "cpu_benchmark"
    title = "CPU benchmark"
    tagline = "See how fast the machines are."
    description = (
        "Hashes the same data over and over and reports how fast it went."
    )
    verification = "One random chunk is redone to check it"
    icon = "gauge"
    fields = [
        Field("iterations", "Iterations", "int", 200_000, min=1000, max=5_000_000),
        Field("chunks", "Tasks", "int", 4, min=1, max=64),
    ]


class BatchNumerical(_MathWorkload):
    id = "batch_numerical"
    title = "Vector maths"
    tagline = "A big vector calculation, split into pieces."
    description = (
        "Works out the squared length of a large vector, in pieces."
    )
    verification = "One random chunk is redone to check it"
    fields = [
        Field("vector_size", "Vector size", "int", 200_000, min=100, max=2_000_000),
        Field("chunks", "Tasks", "int", 4, min=1, max=64),
        Field("seed", "Seed", "int", 42, min=0, advanced=True),
    ]
