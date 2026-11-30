"""User settings and dashboard summary routes."""

from collections import defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models.job import Job
from app.models.node import Node
from app.models.points import PointsTransaction
from app.models.task import Task
from app.models.user import User
from app.models.user_settings import UserSettings
from app.schemas.settings import ActivityPoint, DashboardSummaryOut, SettingsOut, SettingsUpdate
from app.services.points_service import compute_points_summary
from app.scheduler.dispatcher import build_worker_config
from app.services.security import get_current_user
from app.services.ws_hub import hub

router = APIRouter(prefix="/api/v1", tags=["Settings & Dashboard"])


@router.get("/settings", response_model=SettingsOut)
async def get_user_settings(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retrieve persisted resource & safety limits for the authenticated user."""
    res = await db.execute(
        select(UserSettings).where(UserSettings.user_id == current_user.id)
    )
    user_settings = res.scalar_one_or_none()
    if user_settings is None:
        user_settings = UserSettings(user_id=current_user.id)
        db.add(user_settings)
        await db.commit()
        await db.refresh(user_settings)
    return user_settings


@router.put("/settings", response_model=SettingsOut)
async def update_user_settings(
    payload: SettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update persisted resource & safety limits."""
    res = await db.execute(
        select(UserSettings).where(UserSettings.user_id == current_user.id)
    )
    user_settings = res.scalar_one_or_none()
    if user_settings is None:
        user_settings = UserSettings(user_id=current_user.id)
        db.add(user_settings)

    user_settings.max_cpu_percent = payload.max_cpu_percent
    user_settings.max_ram_percent = payload.max_ram_percent
    user_settings.idle_only_mode = payload.idle_only_mode
    user_settings.start_automatically = payload.start_automatically
    user_settings.battery_restrictions = payload.battery_restrictions
    user_settings.temperature_restrictions = payload.temperature_restrictions
    user_settings.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(user_settings)

    # Push the new limits to this user's connected workers immediately.
    nodes_res = await db.execute(select(Node).where(Node.user_id == current_user.id))
    for node in nodes_res.scalars().all():
        await hub.send_to_worker(node.id, await build_worker_config(db, node))
    return user_settings


@router.get("/dashboard/summary", response_model=DashboardSummaryOut)
async def get_dashboard_summary(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Aggregate real metrics for the user's Overview dashboard."""
    app_settings = get_settings()
    points = await compute_points_summary(db, current_user.id)

    nodes_res = await db.execute(select(Node).where(Node.user_id == current_user.id))
    user_nodes = list(nodes_res.scalars().all())
    node_ids = [n.id for n in user_nodes]
    connected_devices = sum(1 for n in user_nodes if n.status in ("online", "busy"))

    jobs_res = await db.execute(
        select(Job).where(Job.user_id == current_user.id).order_by(Job.created_at.desc())
    )
    user_jobs = list(jobs_res.scalars().all())
    active_jobs = sum(1 for j in user_jobs if j.status in ("pending", "running"))
    completed_jobs = sum(1 for j in user_jobs if j.status == "completed")

    total_compute_tasks = 0
    if node_ids:
        tasks_res = await db.execute(
            select(Task).where(
                Task.assigned_node_id.in_(node_ids), Task.status == "completed"
            )
        )
        total_compute_tasks = len(tasks_res.scalars().all())

    tx_res = await db.execute(
        select(PointsTransaction)
        .where(PointsTransaction.user_id == current_user.id)
        .order_by(PointsTransaction.created_at.asc())
    )
    txs = list(tx_res.scalars().all())

    bucket_lp: dict[str, int] = defaultdict(int)
    bucket_tasks: dict[str, int] = defaultdict(int)
    for tx in txs:
        label = tx.created_at.strftime("%H:%M")
        if tx.transaction_type == "reward":
            bucket_lp[label] += tx.amount
            bucket_tasks[label] += 1

    activity_series = [
        ActivityPoint(label=k, lp_earned=bucket_lp[k], tasks_completed=bucket_tasks[k])
        for k in list(bucket_lp.keys())[-12:]
    ]

    recent_activity = [
        {
            "id": tx.id,
            "type": tx.transaction_type,
            "amount": tx.amount,
            "description": tx.description,
            "created_at": tx.created_at.isoformat(),
        }
        for tx in reversed(txs[-8:])
    ]

    return DashboardSummaryOut(
        spendable_balance=points["spendable_balance"],
        lifetime_earned=points["lifetime_earned"],
        lifetime_spent=points["lifetime_spent"],
        reserved_balance=points["reserved_balance"],
        borrow_unlocked=points["borrow_unlocked"],
        borrow_unlock_threshold=points["borrow_unlock_threshold"],
        connected_devices=connected_devices,
        total_devices=len(user_nodes),
        total_compute_tasks=total_compute_tasks,
        active_jobs=active_jobs,
        completed_jobs=completed_jobs,
        demo_reward_rate_per_task=app_settings.demo_lp_reward_per_task,
        activity_series=activity_series,
        recent_activity=recent_activity,
    )

