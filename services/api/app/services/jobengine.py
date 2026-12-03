"""Glue between the workload plugins and the database.

plan_job     runs a workload's plan in a thread, stores the files it produced, turns
             file references into asset ids and returns the tasks to insert
build_view   loads a job's task records and file paths for a workload's advance step
apply_step   stores files from a step, creates the next phase's tasks, or records
             the final result
"""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.asset import Asset
from app.models.job import Job
from app.models.node import Node
from app.models.task import Task
from app.services import storage
from app.workloads import JobView, Plan, PlanError, Step, TaskRecord, TaskSpec, get_workload, task_price


def new_workdir() -> Path:
    return Path(tempfile.mkdtemp(prefix="job-", dir=storage.scratch_dir()))


def drop_workdir(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


async def run_plan(
    workload_type: str, params: dict[str, Any], input_asset: Optional[Asset], workdir: Path
) -> Plan:
    workload = get_workload(workload_type)
    input_path = storage.asset_path(input_asset) if input_asset else None
    if workload.file_input is not None and input_asset is None:
        raise PlanError(f"{workload.title} needs an input file: {workload.file_input.label}.")
    filename = input_asset.filename if input_asset else ""
    return await asyncio.to_thread(workload.plan, dict(params), input_path, filename, workdir)


def plan_units(plan: Plan) -> list[int]:
    return [t.units for t in plan.tasks] + list(plan.future_units)


def reservation(units: list[int], unit_price: float, max_rate: float) -> int:
    return sum(task_price(u, unit_price, max_rate) for u in units)


async def store_files(
    db: AsyncSession, files: dict[str, tuple[Path, str]], *, owner_id: Optional[str], job_id: str
) -> dict[str, str]:
    """Store plan/step files; returns {"file:<key>": "asset:<id>"}."""
    mapping: dict[str, str] = {}
    for key, (path, filename) in files.items():
        asset = await storage.register_file(db, path, filename=filename, owner_id=owner_id, kind="internal", job_id=job_id)
        mapping[f"file:{key}"] = f"asset:{asset.id}"
    return mapping


def resolve(obj: Any, mapping: dict[str, str], input_asset_id: Optional[str]) -> Any:
    """Rewrite file references in task inputs / state to asset references."""
    if isinstance(obj, dict):
        return {k: resolve(v, mapping, input_asset_id) for k, v in obj.items()}
    if isinstance(obj, list):
        return [resolve(v, mapping, input_asset_id) for v in obj]
    if isinstance(obj, str):
        if obj == "input" and input_asset_id:
            return f"asset:{input_asset_id}"
        if obj.startswith("file:"):
            if obj not in mapping:
                raise PlanError(f"Internal error: unknown file reference {obj}.")
            return mapping[obj]
    return obj


def _task_assets_to_ids(spec_input: dict[str, Any]) -> dict[str, Any]:
    """In a task input, store assets as {name: <asset id>} (the worker's format)."""
    data = dict(spec_input)
    assets = data.get("assets") or {}
    data["assets"] = {name: ref[6:] if isinstance(ref, str) and ref.startswith("asset:") else ref for name, ref in assets.items()}
    return data


def make_tasks(job: Job, specs: list[TaskSpec], start_index: int, mapping: dict[str, str]) -> list[Task]:
    tasks = []
    for offset, spec in enumerate(specs):
        resolved = resolve(spec.input, mapping, job.asset_id)
        tasks.append(Task(
            job_id=job.id,
            task_index=start_index + offset,
            status="pending",
            input_data=_task_assets_to_ids(resolved),
            phase=spec.phase,
            units=max(1, int(spec.units)),
            requires=list(spec.requires or get_workload(job.workload_type).requires),
            timeout_seconds=spec.timeout,
            exclude_user_id=spec.exclude_user_id,
        ))
    return tasks


def _collect_asset_refs(obj: Any, out: set[str]) -> None:
    if isinstance(obj, dict):
        for v in obj.values():
            _collect_asset_refs(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _collect_asset_refs(v, out)
    elif isinstance(obj, str) and obj.startswith("asset:"):
        out.add(obj[6:])


async def build_view(db: AsyncSession, job: Job, tasks: list[Task]) -> JobView:
    asset_ids: set[str] = set()
    _collect_asset_refs(job.state or {}, asset_ids)
    for t in tasks:
        asset_ids |= {v for v in (t.input_data.get("assets") or {}).values() if isinstance(v, str)}
        asset_ids |= {v for v in ((t.output_data or {}).get("files") or {}).values() if isinstance(v, str)}
    if job.asset_id:
        asset_ids.add(job.asset_id)
    assets: dict[str, Asset] = {}
    if asset_ids:
        for a in (await db.execute(select(Asset).where(Asset.id.in_(asset_ids)))).scalars():
            assets[a.id] = a
    paths = {aid: storage.asset_path(a) for aid, a in assets.items()}

    node_ids = {t.assigned_node_id for t in tasks if t.assigned_node_id}
    owners: dict[str, str] = {}
    if node_ids:
        for nid, uid in (await db.execute(select(Node.id, Node.user_id).where(Node.id.in_(node_ids)))).all():
            owners[nid] = uid

    records = []
    for t in tasks:
        if t.status != "completed":
            continue
        out = t.output_data or {}
        files = {k: v for k, v in (out.get("files") or {}).items() if v in paths}
        records.append(TaskRecord(
            id=t.id, index=t.task_index, phase=t.phase, input=t.input_data, output=out,
            node_id=t.assigned_node_id, node_user_id=owners.get(t.assigned_node_id or ""),
            inputs={k: paths[v] for k, v in (t.input_data.get("assets") or {}).items() if v in paths},
            files={k: paths[v] for k, v in files.items()},
            file_ids=files,
        ))
    input_asset = assets.get(job.asset_id or "")
    return JobView(
        id=job.id, user_id=job.user_id, params=job.input_params, state=dict(job.state or {}),
        records=records, input_path=paths.get(job.asset_id or ""),
        input_filename=input_asset.filename if input_asset else "", paths=paths,
    )


@dataclass
class StepOutcome:
    new_tasks: list[Task]
    finished: bool


async def apply_step(db: AsyncSession, job: Job, step: Step, next_index: int) -> StepOutcome:
    mapping = await store_files(db, step.files, owner_id=job.user_id, job_id=job.id)
    if step.state is not None:
        job.state = resolve(step.state, mapping, job.asset_id)
    if step.tasks:
        tasks = make_tasks(job, step.tasks, next_index, mapping)
        for t in tasks:
            db.add(t)
        job.total_tasks += len(tasks)
        job.phase = step.phase or tasks[0].phase
        return StepOutcome(new_tasks=tasks, finished=False)

    for path, filename, kind in step.result_files:
        await storage.register_file(db, path, filename=filename, owner_id=job.user_id, kind=kind, job_id=job.id)
    for asset_id, kind in step.result_asset_ids:
        asset = (await db.execute(select(Asset).where(Asset.id == asset_id))).scalar_one_or_none()
        if asset is not None:
            asset.kind = kind
            asset.job_id = job.id
            asset.owner_id = job.user_id
    job.result_data = step.result or {}
    job.phase = "done"
    return StepOutcome(new_tasks=[], finished=True)
