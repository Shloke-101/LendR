"""Network activity (real, aggregated, anonymised) and notifications."""

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models.job import Job
from app.models.node import Node
from app.models.notification import Notification
from app.models.task import Task
from app.models.user import User
from app.scheduler.dispatcher import ACTIVE_TASK_STATES, WORKLOAD_LABELS
from app.schemas.network import NetworkStatsOut, NotificationOut, RecentJobOut
from app.services.security import get_current_user
from app.services.views import _duration, is_listed, job_node_ids, public_ids
from app.services.ws_hub import hub

router = APIRouter(prefix="/api/v1", tags=["Network"])


@router.get("/network/stats", response_model=NetworkStatsOut)
async def network_stats(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    _ = current_user
    connected_ids = await hub.get_connected_worker_ids()
    nodes: list[Node] = []
    if connected_ids:
        nodes = list(
            (
                await db.execute(
                    select(Node).where(Node.id.in_(connected_ids), Node.status != "offline")
                )
            ).scalars()
        )
    sharing = [n for n in nodes if is_listed(n)]
    idle = [n for n in sharing if n.status == "online"]

    active_tasks = (
        await db.execute(select(func.count(Task.id)).where(Task.status.in_(ACTIVE_TASK_STATES)))
    ).scalar_one()
    active_jobs = (
        await db.execute(select(func.count(Job.id)).where(Job.status.in_(["pending", "running"])))
    ).scalar_one()
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    completed_24h = (
        await db.execute(
            select(func.count(Job.id)).where(Job.status == "completed", Job.completed_at >= since)
        )
    ).scalar_one()
    total_users = (await db.execute(select(func.count(User.id)))).scalar_one()

    recent_jobs = list(
        (
            await db.execute(
                select(Job)
                .options(selectinload(Job.tasks))
                .where(Job.status == "completed")
                .order_by(Job.completed_at.desc())
                .limit(8)
            )
        ).scalars()
    )
    pids = await public_ids(db, job_node_ids(recent_jobs))
    recent = [
        RecentJobOut(
            id=j.id,
            kind=j.execution_mode,
            workload_title=WORKLOAD_LABELS.get(j.workload_type, j.workload_type),
            machines=sorted({pids[t.assigned_node_id] for t in j.tasks if t.assigned_node_id in pids}),
            tasks=j.total_tasks,
            duration_seconds=_duration(j.started_at, j.completed_at),
            completed_at=j.completed_at,
        )
        for j in recent_jobs
    ]

    return NetworkStatsOut(
        connected_machines=len(nodes),
        sharing_machines=len(sharing),
        available_machines=len(idle),
        available_cores=sum(n.cpu_cores for n in sharing),
        available_ram=sum(n.available_ram for n in sharing),
        active_tasks=active_tasks,
        active_jobs=active_jobs,
        completed_jobs_24h=completed_24h,
        total_users=total_users,
        recent_completed=recent,
    )


@router.get("/notifications", response_model=list[NotificationOut])
async def list_notifications(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    rows = (
        await db.execute(
            select(Notification)
            .where(Notification.user_id == current_user.id)
            .order_by(Notification.created_at.desc())
            .limit(30)
        )
    ).scalars()
    return list(rows)


@router.post("/notifications/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_notifications_read(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    await db.execute(
        update(Notification)
        .where(Notification.user_id == current_user.id, Notification.read.is_(False))
        .values(read=True)
    )
    await db.commit()
