"""Rent a whole machine by the hour at the owner's rate."""

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models.node import Node
from app.models.notification import Notification
from app.models.rental import Rental
from app.models.user import User
from app.scheduler.dispatcher import load_context, scheduler
from app.services.credits import InsufficientCredits, apply_movement, get_account
from app.services.rentals import settle_rental, used_cost
from app.services.security import get_current_user
from app.services.views import is_listed
from app.services.ws_hub import hub

router = APIRouter(prefix="/api/v1/rentals", tags=["Rentals"])


class RentalCreate(BaseModel):
    machine_id: str = Field(max_length=36)
    hours: int = Field(ge=1, le=720)


class RentalOut(BaseModel):
    id: str
    role: str  # renter | owner
    machine_id: str
    machine_public_id: str
    machine_name: Optional[str]
    hours: int
    hourly_rate: int
    reserved: int
    charged: int
    cost_so_far: int
    status: str
    starts_at: datetime
    ends_at: datetime
    ended_at: Optional[datetime]


def _out(r: Rental, node: Optional[Node], viewer_id: str) -> RentalOut:
    now = datetime.now(timezone.utc)
    owner = r.owner_id == viewer_id
    return RentalOut(
        id=r.id,
        role="owner" if owner else "renter",
        machine_id=r.node_id,
        machine_public_id=node.public_id if node else "removed",
        machine_name=node.device_name if (node and owner) else None,
        hours=r.hours,
        hourly_rate=r.hourly_rate,
        reserved=r.reserved,
        charged=r.charged,
        cost_so_far=used_cost(r, now) if r.status == "active" else r.charged,
        status=r.status,
        starts_at=r.starts_at,
        ends_at=r.ends_at,
        ended_at=r.ended_at,
    )


@router.post("", response_model=RentalOut, status_code=status.HTTP_201_CREATED)
async def create_rental(
    payload: RentalCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Book a machine. The full amount is reserved now; you pay only for the time used."""
    cfg = get_settings()
    if not current_user.borrow_unlocked:
        account = await get_account(db, current_user.id)
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Renting unlocks after you earn {cfg.borrow_unlock_threshold:,} credits by sharing "
            f"your machine ({account.lifetime_earned:,} earned so far).",
        )
    if payload.hours > cfg.max_rental_hours:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Rentals can be at most {cfg.max_rental_hours} hours.")
    node = (await db.execute(select(Node).where(Node.id == payload.machine_id).with_for_update())).scalar_one_or_none()
    if node is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Machine not found.")
    if node.user_id == current_user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot rent your own machine.")
    if node.hourly_rate is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This machine's owner does not offer rentals.")
    if not is_listed(node):
        raise HTTPException(status.HTTP_409_CONFLICT, "That machine is not available right now.")
    ctx = await load_context(db)
    if node.id in ctx.rentals:
        raise HTTPException(status.HTTP_409_CONFLICT, "This machine is already rented.")
    if node.visibility == "circle" and not ctx.in_circle(node.circle_id, current_user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Machine not found.")

    now = datetime.now(timezone.utc)
    rental = Rental(
        node_id=node.id, renter_id=current_user.id, owner_id=node.user_id,
        hours=payload.hours, hourly_rate=node.hourly_rate, reserved=payload.hours * node.hourly_rate,
        status="active", starts_at=now, ends_at=now + timedelta(hours=payload.hours),
    )
    db.add(rental)
    await db.flush()
    try:
        await apply_movement(
            db, user_id=current_user.id, kind="reserve", amount=rental.reserved,
            idempotency_key=f"reserve:rental:{rental.id}",
            description=f"Reserved for renting {node.public_id} ({payload.hours} h)",
            node_id=node.id,
        )
    except InsufficientCredits as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, str(exc))
    db.add(Notification(
        user_id=node.user_id, kind="rental_started", title=f"{node.device_name} was rented",
        body=f"Rented for {payload.hours} h at {node.hourly_rate:,} credits/h. It runs only the renter's jobs until then.",
        link="/rentals",
    ))
    await db.commit()
    for uid in (current_user.id, node.user_id):
        await hub.broadcast_to_user(uid, {"type": "credits_updated"})
        await hub.broadcast_to_user(uid, {"type": "machine_updated"})
    await hub.broadcast_all_ui({"type": "network_updated"})
    scheduler.trigger()
    return _out(rental, node, current_user.id)


@router.get("", response_model=list[RentalOut])
async def list_rentals(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (
        await db.execute(
            select(Rental)
            .where(or_(Rental.renter_id == current_user.id, Rental.owner_id == current_user.id))
            .order_by(Rental.created_at.desc())
            .limit(100)
        )
    ).scalars().all()
    node_ids = {r.node_id for r in rows}
    nodes = {n.id: n for n in (await db.execute(select(Node).where(Node.id.in_(node_ids)))).scalars()} if node_ids else {}
    return [_out(r, nodes.get(r.node_id), current_user.id) for r in rows]


@router.post("/{rental_id}/end", response_model=RentalOut)
async def end_rental(rental_id: str, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """End early (renter or owner). The renter pays for the minutes used."""
    rental = (
        await db.execute(select(Rental).where(Rental.id == rental_id).with_for_update())
    ).scalar_one_or_none()
    if rental is None or current_user.id not in (rental.renter_id, rental.owner_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rental not found.")
    if rental.status != "active":
        raise HTTPException(status.HTTP_409_CONFLICT, "This rental has already ended.")
    users = await settle_rental(db, rental, datetime.now(timezone.utc), early=True)
    await db.commit()
    node = (await db.execute(select(Node).where(Node.id == rental.node_id))).scalar_one_or_none()
    for uid in users:
        await hub.broadcast_to_user(uid, {"type": "credits_updated"})
        await hub.broadcast_to_user(uid, {"type": "machine_updated"})
    scheduler.trigger()
    return _out(rental, node, current_user.id)
