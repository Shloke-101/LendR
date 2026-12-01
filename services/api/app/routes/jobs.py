"""My Jobs: submit (borrow), list, inspect and cancel jobs."""

import asyncio
from collections import defaultdict
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import app.database as database
from app.database import get_db
from app.models.job import Job
from app.models.node import Node
from app.models.task import Task
from app.models.user import User
from app.scheduler.dispatcher import WORKLOAD_LABELS, CancelError, scheduler
from app.schemas.job import JobCreateRequest, JobDetailOut, JobOut
from app.services.credits import InsufficientCredits, apply_movement, get_account
from app.services.security import get_current_user
from app.services.views import is_listed, job_detail_out, job_node_ids, job_out, public_ids
from app.services.workloads import build_task_payloads, job_cost
from app.services.ws_hub import hub

router = APIRouter(prefix="/api/v1/jobs", tags=["Jobs"])

# Serialises the eligibility check + reservation per user within this process; the
# credit account row lock covers concurrent API processes on PostgreSQL.
_user_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)


async def _load_job(db: AsyncSession, job_id: str, user_id: str) -> Job:
    job = (
        await db.execute(
            select(Job)
            .options(selectinload(Job.tasks))
            .where(Job.id == job_id, Job.user_id == user_id)
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
    return job


@router.post("", response_model=JobDetailOut, status_code=status.HTTP_201_CREATED)
async def submit_job(
    payload: JobCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Borrow compute from the network. Requires borrowing to be unlocked (1,000
    lifetime credits earned) and enough available credits. The cost is reserved now,
    paid to the lenders when the result is verified, and refunded if the job fails."""
    if not current_user.borrow_unlocked:
        account = await get_account(db, current_user.id)
        from app.config import get_settings

        threshold = get_settings().borrow_unlock_threshold
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Borrowing unlocks after you earn {threshold:,} credits by sharing your machine "
            f"({account.lifetime_earned:,} earned so far).",
        )

    target: Optional[Node] = None
    if payload.target_machine_id:
        target = (
            await db.execute(select(Node).where(Node.id == payload.target_machine_id))
        ).scalar_one_or_none()
        if target is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Machine not found.")
        if target.user_id == current_user.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot borrow your own machine.")
        if not is_listed(target):
            raise HTTPException(status.HTTP_409_CONFLICT, "That machine is not available right now.")

    params, task_inputs = build_task_payloads(payload.workload_type, payload.input_params)
    cost = job_cost(len(task_inputs))
    label = WORKLOAD_LABELS[payload.workload_type]

    async with _user_locks[current_user.id]:
        job = Job(
            user_id=current_user.id,
            target_node_id=target.id if target else None,
            workload_type=payload.workload_type,
            execution_mode="borrow",
            status="pending",
            total_tasks=len(task_inputs),
            completed_tasks=0,
            input_params=params,
            credit_cost=cost,
            reward_per_task=cost // len(task_inputs),
        )
        db.add(job)
        await db.flush()
        for idx, t_in in enumerate(task_inputs):
            db.add(Task(job_id=job.id, task_index=idx, status="pending", input_data=t_in))
        try:
            await apply_movement(
                db,
                user_id=current_user.id,
                kind="reserve",
                amount=cost,
                idempotency_key=f"reserve:job:{job.id}",
                description=f"Reserved for {label} job ({len(task_inputs)} tasks)",
                job_id=job.id,
            )
        except InsufficientCredits as exc:
            await db.rollback()
            raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, str(exc))
        await db.commit()

    job = await _load_job(db, job.id, current_user.id)
    scheduler.trigger()
    await hub.broadcast_to_user(current_user.id, {"type": "job_updated", "job_id": job.id})
    await hub.broadcast_to_user(current_user.id, {"type": "credits_updated"})
    return job_detail_out(job, await public_ids(db, job_node_ids([job])))


@router.get("", response_model=list[JobOut])
async def list_jobs(
    status_filter: Optional[Literal["pending", "running", "completed", "failed", "cancelled"]] = Query(
        None, alias="status"
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Job)
        .options(selectinload(Job.tasks))
        .where(Job.user_id == current_user.id)
        .order_by(Job.created_at.desc())
        .limit(200)
    )
    if status_filter:
        stmt = stmt.where(Job.status == status_filter)
    jobs = list((await db.execute(stmt)).scalars().all())
    pids = await public_ids(db, job_node_ids(jobs))
    return [job_out(j, pids) for j in jobs]


@router.get("/{job_id}", response_model=JobDetailOut)
async def get_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    job = await _load_job(db, job_id, current_user.id)
    return job_detail_out(job, await public_ids(db, job_node_ids([job])))


@router.post("/{job_id}/cancel", response_model=JobDetailOut)
async def cancel_job(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Cancel a pending or running job; the reserved credits are refunded."""
    user_id = current_user.id
    try:
        await scheduler.cancel_job(database.AsyncSessionLocal, job_id, user_id)
    except CancelError as exc:
        if str(exc) == "not_found":
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found.")
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc))
    db.expire_all()
    job = await _load_job(db, job_id, user_id)
    return job_detail_out(job, await public_ids(db, job_node_ids([job])))
