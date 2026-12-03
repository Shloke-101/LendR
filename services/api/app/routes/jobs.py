"""My Jobs: quote, submit (borrow), list, inspect, download results and cancel."""

import asyncio
from collections import defaultdict
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

import app.database as database
from app.config import get_settings
from app.database import get_db
from app.models.asset import Asset
from app.models.circle import CircleMember
from app.models.job import Job
from app.models.node import Node
from app.models.task import Task
from app.models.user import User
from app.scheduler.dispatcher import CancelError, load_context, scheduler
from app.schemas.job import JobCreateRequest, JobDetailOut, JobOut, OutputFile, QuoteOut
from app.services import jobengine
from app.services.credits import InsufficientCredits, apply_movement, get_account
from app.services.security import get_current_user
from app.services.storage import signed_download_path
from app.services.views import is_listed, job_detail_out, job_node_ids, job_out, public_ids
from app.services.ws_hub import hub
from app.workloads import PlanError, get_workload, task_price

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


async def _validate(db: AsyncSession, payload: JobCreateRequest, user: User) -> tuple[Optional[Asset], Optional[Node]]:
    asset: Optional[Asset] = None
    if payload.asset_id:
        asset = (
            await db.execute(select(Asset).where(Asset.id == payload.asset_id, Asset.owner_id == user.id))
        ).scalar_one_or_none()
        if asset is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Uploaded file not found. Upload it again.")
    if payload.circle_id:
        member = (
            await db.execute(
                select(CircleMember.id).where(
                    CircleMember.circle_id == payload.circle_id, CircleMember.user_id == user.id
                )
            )
        ).first()
        if member is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not a member of that circle.")
    target: Optional[Node] = None
    if payload.target_machine_id:
        target = (
            await db.execute(select(Node).where(Node.id == payload.target_machine_id))
        ).scalar_one_or_none()
        if target is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Machine not found.")
        if target.user_id == user.id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot borrow your own machine.")
        if not is_listed(target):
            raise HTTPException(status.HTTP_409_CONFLICT, "That machine is not available right now.")
    return asset, target


async def _capable_machines(db: AsyncSession, payload: JobCreateRequest, user_id: str, requires: list[str]) -> int:
    """How many connected, sharing machines this job could run on right now."""
    connected = await hub.get_connected_worker_ids()
    if not connected:
        return 0
    nodes = (
        await db.execute(select(Node).where(Node.id.in_(connected), Node.is_lending.is_(True), Node.status.in_(["online", "busy"])))
    ).scalars().all()
    ctx = await load_context(db)
    probe = Job(
        user_id=user_id, workload_type=payload.workload_type, execution_mode="borrow",
        max_rate=payload.max_rate, circle_id=payload.circle_id, target_node_id=payload.target_machine_id,
    )
    need = set(requires) - {"python"}
    return sum(
        1 for n in nodes
        if scheduler._job_allows(n, probe, ctx) and need <= set(n.capabilities or [])
    )


@router.post("/quote", response_model=QuoteOut)
async def quote_job(
    payload: JobCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Price a job before submitting it: how many tasks, the cheapest possible cost and
    the amount that will be reserved at the chosen maximum rate."""
    asset, _ = await _validate(db, payload, current_user)
    workload = get_workload(payload.workload_type)
    workdir = jobengine.new_workdir()
    try:
        plan = await jobengine.run_plan(payload.workload_type, payload.input_params, asset, workdir)
    except PlanError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    finally:
        jobengine.drop_workdir(workdir)
    units = jobengine.plan_units(plan)
    unit_price = workload.price_per_unit()
    return QuoteOut(
        workload_type=workload.id,
        summary=plan.summary,
        tasks=len(plan.tasks),
        units=sum(units),
        unit=workload.unit,
        unit_price=unit_price,
        max_rate=payload.max_rate,
        min_cost=sum(task_price(u, unit_price, 0.25) for u in units),
        reserved_cost=jobengine.reservation(units, unit_price, payload.max_rate),
        machines_available=await _capable_machines(db, payload, current_user.id, workload.requires),
        params=plan.params,
    )


@router.post("", response_model=JobDetailOut, status_code=status.HTTP_201_CREATED)
async def submit_job(
    payload: JobCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Borrow compute from the network. Requires borrowing to be unlocked (1,000
    lifetime credits earned) and enough available credits. The cost at the chosen
    maximum rate is reserved now; lenders are paid their own (lower or equal) prices
    when the result is verified, the rest is refunded, and everything is refunded if
    the job fails."""
    if not current_user.borrow_unlocked:
        account = await get_account(db, current_user.id)
        threshold = get_settings().borrow_unlock_threshold
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Borrowing unlocks after you earn {threshold:,} credits by sharing your machine "
            f"({account.lifetime_earned:,} earned so far).",
        )

    asset, target = await _validate(db, payload, current_user)
    workload = get_workload(payload.workload_type)
    workdir = jobengine.new_workdir()
    try:
        try:
            plan = await jobengine.run_plan(payload.workload_type, payload.input_params, asset, workdir)
        except PlanError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
        if not plan.tasks:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "This job has no work to do.")
        unit_price = workload.price_per_unit()
        cost = jobengine.reservation(jobengine.plan_units(plan), unit_price, payload.max_rate)

        async with _user_locks[current_user.id]:
            job = Job(
                user_id=current_user.id,
                target_node_id=target.id if target else None,
                workload_type=payload.workload_type,
                execution_mode="borrow",
                status="pending",
                total_tasks=len(plan.tasks),
                completed_tasks=0,
                input_params=plan.params,
                credit_cost=cost,
                reward_per_task=0,
                title=payload.title.strip() or workload.title,
                asset_id=asset.id if asset else None,
                unit_price=unit_price,
                max_rate=payload.max_rate,
                speed=payload.speed,
                circle_id=payload.circle_id,
                phase=plan.tasks[0].phase,
            )
            db.add(job)
            await db.flush()
            mapping = await jobengine.store_files(db, plan.files, owner_id=current_user.id, job_id=job.id)
            job.state = jobengine.resolve(plan.state, mapping, job.asset_id)
            for t in jobengine.make_tasks(job, plan.tasks, 0, mapping):
                db.add(t)
            try:
                await apply_movement(
                    db,
                    user_id=current_user.id,
                    kind="reserve",
                    amount=cost,
                    idempotency_key=f"reserve:job:{job.id}",
                    description=f"Reserved for {job.title} ({plan.summary or f'{len(plan.tasks)} tasks'})",
                    job_id=job.id,
                )
            except InsufficientCredits as exc:
                await db.rollback()
                raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, str(exc))
            await db.commit()
    finally:
        jobengine.drop_workdir(workdir)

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


@router.get("/{job_id}/outputs", response_model=list[OutputFile])
async def job_outputs(
    job_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Result files and previews, each with a short-lived signed download link."""
    await _load_job(db, job_id, current_user.id)
    assets = (
        await db.execute(
            select(Asset)
            .where(Asset.job_id == job_id, Asset.owner_id == current_user.id, Asset.kind.in_(["result", "preview"]))
            .order_by(Asset.kind.desc(), Asset.filename.asc())
        )
    ).scalars().all()
    return [
        OutputFile(
            id=a.id, filename=a.filename, kind=a.kind, size_bytes=a.size_bytes,
            content_type=a.content_type, url=signed_download_path(a.id, ttl=3600),
        )
        for a in assets
    ]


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
