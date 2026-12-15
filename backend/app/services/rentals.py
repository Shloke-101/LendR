"""Rental settlement: charge the time used, pay the owner, refund the rest."""

import math
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification
from app.models.rental import Rental
from app.services.credits import apply_movement


def _aware(dt: datetime) -> datetime:
    from datetime import timezone

    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def used_cost(rental: Rental, now: datetime) -> int:
    """Credits for the time used, by the minute, rounded up, capped at the reservation."""
    start, end = _aware(rental.starts_at), _aware(rental.ends_at)
    stop = min(_aware(now), end)
    minutes = max(0.0, (stop - start).total_seconds() / 60.0)
    return min(rental.reserved, math.ceil(minutes * rental.hourly_rate / 60.0 - 1e-9))


async def settle_rental(db: AsyncSession, rental: Rental, now: datetime, *, early: bool) -> set[str]:
    if rental.status != "active":
        return set()
    charge = used_cost(rental, now) if early else rental.reserved
    if charge > 0:
        await apply_movement(
            db, user_id=rental.renter_id, kind="spend", amount=charge,
            idempotency_key=f"spend:rental:{rental.id}",
            description=f"Machine rental ({rental.hours} h booked)",
            node_id=rental.node_id,
        )
        await apply_movement(
            db, user_id=rental.owner_id, kind="earn", amount=charge,
            idempotency_key=f"earn:rental:{rental.id}",
            description="Your machine was rented",
            node_id=rental.node_id,
        )
    leftover = rental.reserved - charge
    if leftover > 0:
        await apply_movement(
            db, user_id=rental.renter_id, kind="refund", amount=leftover,
            idempotency_key=f"refund:rental:{rental.id}",
            description="Unused rental time returned",
            node_id=rental.node_id,
        )
    rental.charged = charge
    rental.status = "ended_early" if early else "completed"
    rental.ended_at = now
    for user_id, title in ((rental.renter_id, "Rental ended"), (rental.owner_id, "Rental of your machine ended")):
        db.add(Notification(
            user_id=user_id, kind="rental_ended", title=title,
            body=f"{charge:,} credits charged for the time used.", link="/rentals",
        ))
    return {rental.renter_id, rental.owner_id}
