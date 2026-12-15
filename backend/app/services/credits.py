"""The only code path that changes credit balances.

Every movement:
  1. locks the user's credit_accounts row (SELECT ... FOR UPDATE on PostgreSQL),
  2. skips if the idempotency key was already used (duplicate prevention),
  3. validates the movement (no negative balances; DB CHECK constraints back this up),
  4. writes one immutable ledger row with the balances after the movement,
  5. updates the account row,
all inside the caller's database transaction. The caller commits.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.credits import CreditAccount, CreditTransaction
from app.models.job import Job
from app.models.notification import Notification
from app.models.user import User


class InsufficientCredits(Exception):
    """Raised when a reservation exceeds the available balance."""


class LedgerError(Exception):
    """Raised when a movement would break ledger invariants (a bug, never user error)."""


async def get_account(db: AsyncSession, user_id: str, *, lock: bool = False) -> CreditAccount:
    stmt = select(CreditAccount).where(CreditAccount.user_id == user_id)
    if lock:
        stmt = stmt.with_for_update()
    account = (await db.execute(stmt)).scalar_one_or_none()
    if account is None:
        account = CreditAccount(
            user_id=user_id, available=0, reserved=0, lifetime_earned=0, lifetime_spent=0
        )
        db.add(account)
        await db.flush()
    return account


async def apply_movement(
    db: AsyncSession,
    *,
    user_id: str,
    kind: str,
    amount: int,
    idempotency_key: str,
    description: str,
    job_id: str | None = None,
    task_id: str | None = None,
    node_id: str | None = None,
) -> CreditTransaction | None:
    """Apply one ledger movement. Returns None if the key was already applied."""
    if kind not in ("earn", "reserve", "spend", "refund"):
        raise LedgerError(f"Unknown movement type {kind!r}")
    if not isinstance(amount, int) or amount <= 0:
        raise LedgerError(f"Movement amount must be a positive integer, got {amount!r}")

    account = await get_account(db, user_id, lock=True)

    existing = await db.execute(
        select(CreditTransaction.id).where(CreditTransaction.idempotency_key == idempotency_key)
    )
    if existing.first() is not None:
        return None

    if kind == "earn":
        account.available += amount
        account.lifetime_earned += amount
    elif kind == "reserve":
        if account.available < amount:
            raise InsufficientCredits(
                f"Insufficient credits: need {amount}, available {account.available}."
            )
        account.available -= amount
        account.reserved += amount
    elif kind == "spend":
        if account.reserved < amount:
            raise LedgerError(f"Cannot spend {amount}: only {account.reserved} reserved.")
        account.reserved -= amount
        account.lifetime_spent += amount
    elif kind == "refund":
        if account.reserved < amount:
            raise LedgerError(f"Cannot refund {amount}: only {account.reserved} reserved.")
        account.reserved -= amount
        account.available += amount
    account.updated_at = datetime.now(timezone.utc)

    tx = CreditTransaction(
        user_id=user_id,
        job_id=job_id,
        task_id=task_id,
        node_id=node_id,
        type=kind,
        amount=amount,
        available_after=account.available,
        reserved_after=account.reserved,
        idempotency_key=idempotency_key,
        description=description[:255],
    )
    db.add(tx)
    await db.flush()

    if kind == "earn":
        await _maybe_unlock(db, user_id, account)
    return tx


async def _maybe_unlock(db: AsyncSession, user_id: str, account: CreditAccount) -> None:
    threshold = get_settings().borrow_unlock_threshold
    if account.lifetime_earned < threshold:
        return
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
    if user.borrow_unlocked_at is not None:
        return
    user.borrow_unlocked_at = datetime.now(timezone.utc)
    db.add(
        Notification(
            user_id=user_id,
            kind="unlock",
            title="Borrowing unlocked",
            body=(
                f"You earned {threshold:,} credits by contributing compute. You can now "
                "borrow resources from the LendR network."
            ),
            link="/jobs",
        )
    )
    await db.flush()


CONTRIBUTION_WINDOW = timedelta(hours=24)


async def contribution_earned(db: AsyncSession, user_ids: set[str]) -> dict[str, int]:
    """Platform-funded credits each user earned in the last 24 hours."""
    if not user_ids:
        return {}
    since = datetime.now(timezone.utc) - CONTRIBUTION_WINDOW
    rows = await db.execute(
        select(CreditTransaction.user_id, func.coalesce(func.sum(CreditTransaction.amount), 0))
        .join(Job, CreditTransaction.job_id == Job.id)
        .where(
            CreditTransaction.user_id.in_(user_ids),
            CreditTransaction.type == "earn",
            CreditTransaction.created_at >= since,
            Job.execution_mode == "platform",
        )
        .group_by(CreditTransaction.user_id)
    )
    earned = {uid: 0 for uid in user_ids}
    earned.update({uid: int(total) for uid, total in rows.all()})
    return earned


def contribution_remaining(earned: int) -> int | None:
    """Credits still allowed today, or None when there is no cap."""
    cap = get_settings().platform_daily_earn_cap
    return None if cap <= 0 else max(0, cap - earned)


def summarize(account: CreditAccount, user: User) -> dict:
    threshold = get_settings().borrow_unlock_threshold
    earned = account.lifetime_earned
    return {
        "available": account.available,
        "reserved": account.reserved,
        "lifetime_earned": earned,
        "lifetime_spent": account.lifetime_spent,
        "unlock_threshold": threshold,
        "remaining_to_unlock": max(0, threshold - earned),
        "progress_percent": min(100.0, round(earned * 100.0 / threshold, 1)) if threshold else 100.0,
        "borrow_unlocked": user.borrow_unlocked,
        "borrow_unlocked_at": user.borrow_unlocked_at,
    }
