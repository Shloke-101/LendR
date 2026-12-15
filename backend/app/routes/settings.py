"""Resource limits the user's workers must respect (pushed to workers live)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.node import Node
from app.models.user import User
from app.models.user_settings import UserSettings
from app.scheduler.dispatcher import build_worker_config
from app.schemas.settings import SettingsOut, SettingsUpdate
from app.services.security import get_current_user
from app.services.ws_hub import hub

router = APIRouter(prefix="/api/v1", tags=["Settings"])


async def _get_or_create(db: AsyncSession, user_id: str) -> UserSettings:
    us = (await db.execute(select(UserSettings).where(UserSettings.user_id == user_id))).scalar_one_or_none()
    if us is None:
        us = UserSettings(user_id=user_id)
        db.add(us)
        await db.flush()
    return us


@router.get("/settings", response_model=SettingsOut)
async def get_user_settings(
    current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
):
    us = await _get_or_create(db, current_user.id)
    await db.commit()
    await db.refresh(us)
    return us


@router.put("/settings", response_model=SettingsOut)
async def update_user_settings(
    payload: SettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    us = await _get_or_create(db, current_user.id)
    us.max_cpu_percent = payload.max_cpu_percent
    us.max_ram_percent = payload.max_ram_percent
    us.battery_restrictions = payload.battery_restrictions
    us.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(us)
    for node in (await db.execute(select(Node).where(Node.user_id == current_user.id))).scalars():
        await hub.send_to_worker(node.id, await build_worker_config(db, node))
    return us
