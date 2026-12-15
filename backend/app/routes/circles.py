"""Friend circles: private groups that share machines among their members."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models.circle import Circle, CircleMember, new_invite_code
from app.models.node import Node
from app.models.user import User
from app.scheduler.dispatcher import scheduler
from app.services.security import get_current_user
from app.services.ws_hub import hub

router = APIRouter(prefix="/api/v1/circles", tags=["Circles"])

MAX_CIRCLES_PER_USER = 20
MAX_MEMBERS = 100


class CircleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=60)

    @field_validator("name")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = " ".join(v.split())
        if len(v) < 2:
            raise ValueError("Name must be at least 2 characters.")
        return v


class CircleJoin(BaseModel):
    invite_code: str = Field(min_length=4, max_length=16)


class MemberOut(BaseModel):
    user_id: str
    full_name: str
    role: str
    joined_at: datetime
    machines_shared: int


class CircleOut(BaseModel):
    id: str
    name: str
    role: str
    invite_code: str | None
    members: list[MemberOut]
    machines_shared: int
    created_at: datetime


async def _circle_out(db: AsyncSession, circle: Circle, viewer_id: str) -> CircleOut:
    member_ids = [m.user_id for m in circle.members]
    names = {u.id: u.full_name for u in (await db.execute(select(User).where(User.id.in_(member_ids)))).scalars()} if member_ids else {}
    shared = {
        uid: int(n)
        for uid, n in (
            await db.execute(
                select(Node.user_id, func.count(Node.id))
                .where(Node.circle_id == circle.id, Node.visibility == "circle")
                .group_by(Node.user_id)
            )
        ).all()
    }
    role = next((m.role for m in circle.members if m.user_id == viewer_id), "member")
    return CircleOut(
        id=circle.id,
        name=circle.name,
        role=role,
        invite_code=circle.invite_code,
        members=sorted(
            [MemberOut(user_id=m.user_id, full_name=names.get(m.user_id, "Member"), role=m.role,
                       joined_at=m.joined_at, machines_shared=shared.get(m.user_id, 0)) for m in circle.members],
            key=lambda m: (m.role != "owner", m.full_name.lower()),
        ),
        machines_shared=sum(shared.values()),
        created_at=circle.created_at,
    )


async def _load(db: AsyncSession, circle_id: str, user: User) -> Circle:
    circle = (
        await db.execute(
            select(Circle).options(selectinload(Circle.members)).where(Circle.id == circle_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if circle is None or user.id not in {m.user_id for m in circle.members}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Circle not found.")
    return circle


@router.get("", response_model=list[CircleOut])
async def list_circles(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    ids = [cid for (cid,) in (await db.execute(select(CircleMember.circle_id).where(CircleMember.user_id == current_user.id))).all()]
    if not ids:
        return []
    circles = (
        await db.execute(select(Circle).options(selectinload(Circle.members)).where(Circle.id.in_(ids)).order_by(Circle.created_at.asc()))
    ).scalars().all()
    return [await _circle_out(db, c, current_user.id) for c in circles]


@router.post("", response_model=CircleOut, status_code=status.HTTP_201_CREATED)
async def create_circle(payload: CircleCreate, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    count = (await db.execute(select(func.count(CircleMember.id)).where(CircleMember.user_id == current_user.id))).scalar_one()
    if count >= MAX_CIRCLES_PER_USER:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"You can be in at most {MAX_CIRCLES_PER_USER} circles.")
    circle = Circle(name=payload.name, owner_id=current_user.id)
    db.add(circle)
    await db.flush()
    db.add(CircleMember(circle_id=circle.id, user_id=current_user.id, role="owner"))
    await db.commit()
    return await _circle_out(db, await _load(db, circle.id, current_user), current_user.id)


@router.post("/join", response_model=CircleOut)
async def join_circle(payload: CircleJoin, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    code = payload.invite_code.strip().upper()
    circle = (
        await db.execute(select(Circle).options(selectinload(Circle.members)).where(Circle.invite_code == code))
    ).scalar_one_or_none()
    if circle is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No circle has that invite code.")
    if current_user.id in {m.user_id for m in circle.members}:
        raise HTTPException(status.HTTP_409_CONFLICT, "You are already in this circle.")
    if len(circle.members) >= MAX_MEMBERS:
        raise HTTPException(status.HTTP_409_CONFLICT, "This circle is full.")
    notify = [m.user_id for m in circle.members]
    circle_id = circle.id
    db.add(CircleMember(circle_id=circle_id, user_id=current_user.id, role="member"))
    await db.commit()
    for uid in notify:
        await hub.broadcast_to_user(uid, {"type": "circles_updated"})
    scheduler.trigger()
    return await _circle_out(db, await _load(db, circle_id, current_user), current_user.id)


@router.post("/{circle_id}/invite", response_model=CircleOut)
async def rotate_invite(circle_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    circle = await _load(db, circle_id, current_user)
    if circle.owner_id != current_user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the circle owner can change the invite code.")
    circle.invite_code = new_invite_code()
    await db.commit()
    return await _circle_out(db, circle, current_user.id)


@router.post("/{circle_id}/leave", status_code=status.HTTP_204_NO_CONTENT)
async def leave_circle(circle_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Leave a circle. If the owner leaves, the circle is deleted. Machines you shared
    with it go back to being private (not listed) until you choose again."""
    circle = await _load(db, circle_id, current_user)
    mine = (await db.execute(select(Node).where(Node.user_id == current_user.id, Node.circle_id == circle.id))).scalars().all()
    for node in mine:
        node.circle_id = None
        node.visibility = "public"
        node.is_lending = False
    if circle.owner_id == current_user.id:
        others = (await db.execute(select(Node).where(Node.circle_id == circle.id))).scalars().all()
        for node in others:
            node.circle_id = None
            node.visibility = "public"
            node.is_lending = False
        await db.delete(circle)
    else:
        member = next(m for m in circle.members if m.user_id == current_user.id)
        await db.delete(member)
    await db.commit()
    scheduler.trigger()
