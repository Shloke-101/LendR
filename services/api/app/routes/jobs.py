"""Job submission, listing, cancellation, and marketplace routes."""

import asyncio
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.database import get_db
from app.models.job import Job
from app.models.node import Node
from app.models.task import Task
from app.models.user import User
from app.scheduler.dispatcher import scheduler
from app.schemas.job import (
    JobCreateRequest,
    JobDetailOut,
    JobOut,
    MarketplaceWorkloadOut,
    TaskOut,
)
from app.services.points_service import compute_points_summary, record_transaction_idempotent
from app.services.workloads import (
    build_task_payloads,
    estimate_job_lp_cost,
    get_marketplace_catalog,
)
from app.services.ws_hub import hub
from app.services.security import get_current_user

router = APIRouter(prefix="/api/v1", tags=["Jobs & Marketplace"])

# Serialises balance check + reservation per user so concurrent peer_borrow
# submissions cannot overspend (a row lock is also taken on PostgreSQL).
_user_spend_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


def _serialize_job(job: Job, node_names: dict[str, str]) -> JobOut:
    assigned = sorted(
        {
            node_names[t.assigned_node_id]
            for t in job.tasks
            if t.assigned_node_id and t.assigned_node_id in node_names
        }
    )
    return JobOut(
        id=job.id,
        user_id=job.user_id,
        workload_type=job.workload_type,
        execution_mode=job.execution_mode,
        status=job.status,
        total_tasks=job.total_tasks,
        completed_tasks=job.completed_tasks,
        input_params=job.input_params,
        result_data=job.result_data,
        error_message=job.error_message,
        lp_cost=job.lp_cost,
        lp_reward_per_task=job.lp_reward_per_task,
        created_at=job.created_at,
        completed_at=job.completed_at,
        assigned_devices=assigned,
    )


async def _load_node_name_map(db: AsyncSession, jobs: list[Job]) -> dict[str, str]:
    node_ids = {
        t.assigned_node_id
        for j in jobs
        for t in j.tasks
        if t.assigned_node_id is not None
    }
    if not node_ids:
        return {}
    res = await db.execute(select(Node).where(Node.id.in_(node_ids)))
    return {n.id: n.device_name for n in res.scalars().all()}


@router.get("/marketplace/workloads", response_model=list[MarketplaceWorkloadOut])
async def list_marketplace_workloads():
    """Return predefined, allowlisted computational workloads."""
    return get_marketplace_catalog()


@router.post("/jobs", response_model=JobDetailOut, status_code=status.HTTP_201_CREATED)
async def create_job(
    payload: JobCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a distributed job, split into tasks, reserve LP if peer_borrow, and schedule."""
    normalized_params, task_inputs = build_task_payloads(
        payload.workload_type, payload.input_params
    )
    lp_cost = estimate_job_lp_cost(
        payload.workload_type, len(task_inputs), payload.execution_mode
    )

    settings = get_settings()
    async with _user_spend_locks[current_user.id]:
        if payload.execution_mode == "peer_borrow":
            await db.execute(
                select(User.id).where(User.id == current_user.id).with_for_update()
            )
            summary = await compute_points_summary(db, current_user.id)
            if not summary["borrow_unlocked"]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        f"Peer borrowing unlocks at {summary['borrow_unlock_threshold']} "
                        f"lifetime LP (current: {summary['lifetime_earned']} LP)."
                    ),
                )
            if summary["spendable_balance"] < lp_cost:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Insufficient spendable LP: need {lp_cost} LP, "
                        f"available {summary['spendable_balance']} LP."
                    ),
                )

        # peer_borrow: lenders are paid out of lp_cost, so show the per-task share.
        reward_per_task = (
            lp_cost // len(task_inputs)
            if payload.execution_mode == "peer_borrow"
            else settings.demo_lp_reward_per_task
        )
        job = Job(
            user_id=current_user.id,
            workload_type=payload.workload_type,
            execution_mode=payload.execution_mode,
            status="pending",
            total_tasks=len(task_inputs),
            completed_tasks=0,
            input_params=normalized_params,
            lp_cost=lp_cost,
            lp_reward_per_task=reward_per_task,
        )
        db.add(job)
        await db.flush()

        for idx, t_in in enumerate(task_inputs):
            db.add(Task(job_id=job.id, task_index=idx, status="pending", input_data=t_in))
        await db.flush()

        if payload.execution_mode == "peer_borrow" and lp_cost > 0:
            await record_transaction_idempotent(
                db,
                user_id=current_user.id,
                job_id=job.id,
                transaction_type="reserve",
                amount=lp_cost,
                idempotency_key=f"reserve:job:{job.id}",
                description=f"Reserved {lp_cost} LP for {payload.workload_type}",
            )

        await db.commit()

    # Reload with tasks
    res = await db.execute(
        select(Job).options(selectinload(Job.tasks)).where(Job.id == job.id)
    )
    saved_job = res.scalar_one()

    scheduler.trigger()
    await hub.broadcast_to_user(
        current_user.id, {"type": "job_updated", "job_id": saved_job.id}
    )
    await hub.broadcast_to_user(current_user.id, {"type": "points_updated"})

    return JobDetailOut(
        **_serialize_job(saved_job, {}).model_dump(),
        tasks=[TaskOut.model_validate(t) for t in saved_job.tasks],
    )


@router.get("/jobs", response_model=list[JobOut])
async def list_jobs(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List jobs submitted by the current user (most recent first)."""
    res = await db.execute(
        select(Job)
        .options(selectinload(Job.tasks))
        .where(Job.user_id == current_user.id)
        .order_by(Job.created_at.desc())
    )
    jobs = list(res.scalars().all())
    node_names = await _load_node_name_map(db, jobs)
    return [_serialize_job(j, node_names) for j in jobs]


@router.get("/jobs/{job_id}", response_model=JobDetailOut)
async def get_job_detail(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve a specific job and all its task chunks."""
    res = await db.execute(
        select(Job)
        .options(selectinload(Job.tasks))
        .where(Job.id == job_id, Job.user_id == current_user.id)
    )
    job = res.scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    node_names = await _load_node_name_map(db, [job])
    return JobDetailOut(
        **_serialize_job(job, node_names).model_dump(),
        tasks=[TaskOut.model_validate(t) for t in job.tasks],
    )


@router.post("/jobs/{job_id}/cancel", response_model=JobOut)
async def cancel_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Cancel an in-progress or pending job and refund any reserved LP."""
    res = await db.execute(
        select(Job)
        .options(selectinload(Job.tasks))
        .where(Job.id == job_id, Job.user_id == current_user.id)
    )
    job = res.scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    if job.status in ("completed", "failed", "cancelled"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot cancel job in '{job.status}' state.",
        )

    now = datetime.now(timezone.utc)
    job.status = "cancelled"
    job.completed_at = now
    for t in job.tasks:
        if t.status in ("pending", "assigned", "running"):
            t.status = "cancelled"
            t.completed_at = now

    if job.execution_mode == "peer_borrow" and job.lp_cost > 0:
        await record_transaction_idempotent(
            db,
            user_id=current_user.id,
            job_id=job.id,
            transaction_type="release",
            amount=job.lp_cost,
            idempotency_key=f"release:job:{job.id}",
            description=f"Released {job.lp_cost} LP on job cancellation",
        )

    await db.commit()
    await db.refresh(job)
    await hub.broadcast_to_user(current_user.id, {"type": "job_updated", "job_id": job.id})
    await hub.broadcast_to_user(current_user.id, {"type": "points_updated"})
    node_names = await _load_node_name_map(db, [job])
    return _serialize_job(job, node_names)

