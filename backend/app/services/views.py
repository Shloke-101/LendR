"""Serialisers shared by several routes (DB rows -> API schemas)."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.credits import CreditTransaction
from app.models.job import Job
from app.models.node import Node
from app.models.task import Task
from app.schemas.job import JobDetailOut, JobOut, TaskOut
from app.schemas.machine import MachineOut, MarketplaceMachineOut
from app.services.pricing import node_tier
from app.services.ws_hub import hub
from app.workloads import REGISTRY, workload_title


async def machine_stats(db: AsyncSession, node_ids: list[str]) -> dict[str, tuple[int, int]]:
    """node_id -> (verified tasks completed, credits earned)."""
    if not node_ids:
        return {}
    stats = {nid: [0, 0] for nid in node_ids}
    done = await db.execute(
        select(Task.assigned_node_id, func.count(Task.id))
        .where(Task.assigned_node_id.in_(node_ids), Task.status == "completed")
        .group_by(Task.assigned_node_id)
    )
    for nid, count in done.all():
        stats[nid][0] = int(count)
    earned = await db.execute(
        select(CreditTransaction.node_id, func.sum(CreditTransaction.amount))
        .where(CreditTransaction.node_id.in_(node_ids), CreditTransaction.type == "earn")
        .group_by(CreditTransaction.node_id)
    )
    for nid, total in earned.all():
        stats[nid][1] = int(total or 0)
    return {k: (v[0], v[1]) for k, v in stats.items()}


def machine_out(node: Node, stats: tuple[int, int] = (0, 0)) -> MachineOut:
    connected = node.status != "offline" and hub.is_worker_connected_sync(node.id)
    tier = node_tier(node)
    return MachineOut(
        id=node.id,
        name=node.device_name,
        public_id=node.public_id,
        status=node.status if connected else "offline",
        connected=connected,
        is_sharing=node.is_lending,
        ever_connected=node.first_connected_at is not None,
        operating_system=node.operating_system,
        cpu_model=node.cpu_model,
        cpu_cores=node.cpu_cores,
        total_ram=node.total_ram,
        available_ram=node.available_ram,
        cpu_usage=node.cpu_usage,
        ram_usage=node.ram_usage,
        gpu_info=node.gpu_info,
        worker_version=node.worker_version,
        current_workload=node.current_workload if connected else None,
        last_heartbeat=node.last_heartbeat,
        created_at=node.created_at,
        tasks_completed=stats[0],
        credits_earned=stats[1],
        capabilities=list(node.capabilities or []),
        rate_multiplier=node.rate_multiplier,
        hourly_rate=node.hourly_rate,
        visibility=node.visibility,
        circle_id=node.circle_id,
        accepted_workloads=node.accepted_workloads,
        reputation=node.reputation,
        verified_tasks=node.verified_tasks,
        failed_verifications=node.failed_verifications,
        device_tier=tier.id,
        device_tier_label=tier.label,
        max_rate_multiplier=tier.max_rate_multiplier,
        max_hourly_rate=tier.max_hourly_rate,
    )


def is_listed(node: Node) -> bool:
    """A machine is shown in the marketplace only while connected and sharing."""
    return (
        node.is_lending
        and node.status in ("online", "busy")
        and hub.is_worker_connected_sync(node.id)
    )


def marketplace_out(
    node: Node,
    tasks_completed: int,
    viewer_id: str,
    *,
    renter_id: str | None = None,
    circle_name: str | None = None,
) -> MarketplaceMachineOut:
    listed = is_listed(node)
    busy = node.status == "busy"
    tier = node_tier(node)
    idle_cores = round(node.cpu_cores * max(0.0, 100.0 - node.cpu_usage) / 100.0)
    return MarketplaceMachineOut(
        id=node.id,
        public_id=node.public_id,
        status=node.status if listed else ("paused" if node.status == "paused" else "offline"),
        available_now=listed and not busy,
        operating_system=node.operating_system,
        cpu_model=node.cpu_model,
        cpu_cores=node.cpu_cores,
        available_cores=max(0, min(node.cpu_cores, idle_cores)) if listed else 0,
        total_ram=node.total_ram,
        available_ram=node.available_ram if listed else 0,
        cpu_usage=node.cpu_usage,
        gpu_available=bool(node.gpu_info),
        gpu_info=(node.gpu_info or "").replace(" (info-only)", "") or None,
        last_heartbeat=node.last_heartbeat,
        credits_per_task=get_settings().borrow_credits_per_task,
        tasks_completed=tasks_completed,
        is_own=node.user_id == viewer_id,
        capabilities=list(node.capabilities or []),
        rate_multiplier=node.rate_multiplier,
        hourly_rate=node.hourly_rate,
        rentable=node.hourly_rate is not None and listed and renter_id is None,
        rented=renter_id is not None,
        rented_by_you=renter_id == viewer_id,
        device_tier=tier.id,
        device_tier_label=tier.label,
        reputation=node.reputation,
        verified_tasks=node.verified_tasks,
        visibility=node.visibility,
        circle_name=circle_name,
        accepted_workloads=node.accepted_workloads,
    )


def _duration(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None:
        return None
    if start.tzinfo is None and end.tzinfo is not None:
        start = start.replace(tzinfo=end.tzinfo)
    if end.tzinfo is None and start.tzinfo is not None:
        end = end.replace(tzinfo=start.tzinfo)
    return round((end - start).total_seconds(), 2)


async def public_ids(db: AsyncSession, node_ids: set[str]) -> dict[str, str]:
    node_ids = {n for n in node_ids if n}
    if not node_ids:
        return {}
    res = await db.execute(select(Node).where(Node.id.in_(node_ids)))
    return {n.id: n.public_id for n in res.scalars().all()}


def job_out(job: Job, pids: dict[str, str]) -> JobOut:
    assigned = sorted({pids[t.assigned_node_id] for t in job.tasks if t.assigned_node_id in pids})
    workload = REGISTRY.get(job.workload_type)
    return JobOut(
        id=job.id,
        title=job.title or workload_title(job.workload_type),
        workload_type=job.workload_type,
        workload_title=workload_title(job.workload_type),
        category=workload.category if workload else "",
        status=job.status,
        phase=job.phase,
        total_tasks=job.total_tasks,
        completed_tasks=job.completed_tasks,
        input_params=job.input_params,
        result_data=job.result_data,
        error_message=job.error_message,
        credit_cost=job.credit_cost,
        credit_spent=job.credit_spent,
        unit_price=job.unit_price,
        max_rate=job.max_rate,
        speed=job.speed,
        circle_id=job.circle_id,
        target_machine_public_id=pids.get(job.target_node_id or ""),
        assigned_machines=assigned,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        duration_seconds=_duration(job.started_at, job.completed_at),
    )


def job_detail_out(job: Job, pids: dict[str, str]) -> JobDetailOut:
    return JobDetailOut(
        **job_out(job, pids).model_dump(),
        tasks=[
            TaskOut(
                id=t.id,
                task_index=t.task_index,
                status=t.status,
                phase=t.phase,
                units=t.units,
                price=t.price,
                machine_public_id=pids.get(t.assigned_node_id or ""),
                input_data=t.input_data,
                output_data=t.output_data,
                retry_count=t.retry_count,
                error_message=t.error_message,
                started_at=t.started_at,
                completed_at=t.completed_at,
            )
            for t in job.tasks
        ],
    )


def job_node_ids(jobs: list[Job]) -> set[str]:
    ids: set[str] = set()
    for j in jobs:
        if j.target_node_id:
            ids.add(j.target_node_id)
        ids |= {t.assigned_node_id for t in j.tasks if t.assigned_node_id}
    return ids
