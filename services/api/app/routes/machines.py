"""My Machines: register, list, inspect, share/stop sharing, rotate key, remove."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.credits import CreditTransaction
from app.models.job import Job
from app.models.node import Node
from app.models.task import Task
from app.models.user import User
import app.database as database
from app.scheduler.dispatcher import (
    ACTIVE_TASK_STATES,
    CancelError,
    build_worker_config,
    idle_status,
    scheduler,
)
from app.schemas.machine import (
    MachineCreate,
    MachineDetailOut,
    MachineOut,
    MachineTaskOut,
    MachineWithKey,
    SharingUpdate,
)
from app.services.security import generate_node_token, get_current_user, make_connect_key
from app.services.views import machine_out, machine_stats
from app.services.ws_hub import hub

router = APIRouter(prefix="/api/v1/machines", tags=["Machines"])

MAX_MACHINES_PER_USER = 10


async def _own_node(db: AsyncSession, machine_id: str, user: User) -> Node:
    node = (
        await db.execute(select(Node).where(Node.id == machine_id, Node.user_id == user.id))
    ).scalar_one_or_none()
    if node is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Machine not found.")
    return node


async def _broadcast(user_id: str) -> None:
    await hub.broadcast_to_user(user_id, {"type": "machine_updated"})
    await hub.broadcast_all_ui({"type": "network_updated"})


@router.post("", response_model=MachineWithKey, status_code=status.HTTP_201_CREATED)
async def register_machine(
    payload: MachineCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Register a computer. It stays offline until a worker connects with the key."""
    count = (
        await db.execute(select(func.count(Node.id)).where(Node.user_id == current_user.id))
    ).scalar_one()
    if count >= MAX_MACHINES_PER_USER:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"You can register up to {MAX_MACHINES_PER_USER} machines.")
    dup = await db.execute(
        select(Node.id).where(Node.user_id == current_user.id, Node.device_name == payload.name)
    )
    if dup.first() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a machine with this name.")

    raw_token, token_hash = generate_node_token()
    node = Node(
        user_id=current_user.id,
        device_name=payload.name,
        status="offline",
        is_lending=False,
        credential_hash=token_hash,
    )
    db.add(node)
    await db.commit()
    await db.refresh(node)
    await _broadcast(current_user.id)
    return MachineWithKey(machine=machine_out(node), connect_key=make_connect_key(node.id, raw_token))


@router.get("", response_model=list[MachineOut])
async def list_my_machines(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    nodes = list(
        (
            await db.execute(
                select(Node).where(Node.user_id == current_user.id).order_by(Node.created_at.asc())
            )
        ).scalars()
    )
    stats = await machine_stats(db, [n.id for n in nodes])
    return [machine_out(n, stats.get(n.id, (0, 0))) for n in nodes]


@router.get("/{machine_id}", response_model=MachineDetailOut)
async def get_machine(
    machine_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    node = await _own_node(db, machine_id, current_user)
    stats = await machine_stats(db, [node.id])
    rows = (
        await db.execute(
            select(Task, Job)
            .join(Job, Task.job_id == Job.id)
            .where(Task.assigned_node_id == node.id)
            .order_by(Task.completed_at.desc().nullsfirst(), Task.created_at.desc())
            .limit(25)
        )
    ).all()
    earned_by_task = {
        tid: amt
        for tid, amt in (
            await db.execute(
                select(CreditTransaction.task_id, CreditTransaction.amount).where(
                    CreditTransaction.node_id == node.id, CreditTransaction.type == "earn"
                )
            )
        ).all()
    }
    recent = [
        MachineTaskOut(
            task_id=t.id,
            job_id=j.id,
            job_kind=j.execution_mode,
            workload_type=j.workload_type,
            status=t.status,
            duration_ms=(t.output_data or {}).get("duration_ms") if t.output_data else None,
            credits_earned=int(earned_by_task.get(t.id, 0)),
            completed_at=t.completed_at,
        )
        for t, j in rows
    ]
    return MachineDetailOut(**machine_out(node, stats[node.id]).model_dump(), recent_tasks=recent)


@router.post("/{machine_id}/sharing", response_model=MachineOut)
async def set_sharing(
    machine_id: str,
    payload: SharingUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Start or stop sharing. A busy machine finishes its current task first."""
    node = await _own_node(db, machine_id, current_user)
    node.is_lending = payload.is_sharing
    if node.status in ("online", "paused"):
        node.status = idle_status(node)
    await db.commit()
    await db.refresh(node)
    await hub.send_to_worker(node.id, await build_worker_config(db, node))
    await _broadcast(current_user.id)
    scheduler.trigger()
    stats = await machine_stats(db, [node.id])
    return machine_out(node, stats[node.id])


@router.post("/{machine_id}/key", response_model=MachineWithKey)
async def rotate_key(
    machine_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Issue a new connect key. The old key stops working and its worker is disconnected."""
    node = await _own_node(db, machine_id, current_user)
    raw_token, token_hash = generate_node_token()
    node.credential_hash = token_hash
    await db.commit()
    await hub.disconnect_worker(node.id)
    await db.refresh(node)
    return MachineWithKey(machine=machine_out(node), connect_key=make_connect_key(node.id, raw_token))


@router.delete("/{machine_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_machine(
    machine_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    node = await _own_node(db, machine_id, current_user)
    active = await db.execute(
        select(Task.id).where(Task.assigned_node_id == node.id, Task.status.in_(ACTIVE_TASK_STATES))
    )
    if active.first() is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This machine is running a task. Stop sharing and wait for it to finish first.",
        )
    # Queued jobs that targeted this machine can no longer run where the borrower
    # asked: cancel and refund them instead of letting them run elsewhere.
    targeted = (
        await db.execute(
            select(Job.id, Job.user_id).where(
                Job.target_node_id == node.id, Job.status.in_(["pending", "running"])
            )
        )
    ).all()
    for job_id, owner_id in targeted:
        if owner_id is None:
            continue  # contribution tasks are cleaned up by the scheduler
        try:
            await scheduler.cancel_job(
                database.AsyncSessionLocal,
                job_id,
                owner_id,
                reason="The machine this job targeted was removed by its owner.",
            )
        except CancelError:
            pass
    await hub.disconnect_worker(node.id)
    await db.delete(node)
    await db.commit()
    await _broadcast(current_user.id)
