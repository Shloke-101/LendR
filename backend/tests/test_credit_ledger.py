"""Credit ledger invariants: balances, reservations, refunds, idempotency, unlock."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.credits import CreditAccount, CreditTransaction
from app.models.user import User
from app.services.credits import InsufficientCredits, LedgerError, apply_movement, get_account


async def _user(db, email="a@example.com") -> User:
    user = User(full_name="Test User", email=email, password_hash="x")
    db.add(user)
    await db.flush()
    db.add(CreditAccount(user_id=user.id, available=0, reserved=0, lifetime_earned=0, lifetime_spent=0))
    await db.flush()
    return user


async def _ledger_matches_account(db, user_id: str) -> bool:
    """Replaying the ledger must reproduce the account row exactly."""
    rows = (
        await db.execute(
            select(CreditTransaction).where(CreditTransaction.user_id == user_id)
        )
    ).scalars().all()
    avail = reserved = earned = spent = 0
    for r in rows:
        if r.type == "earn":
            avail += r.amount
            earned += r.amount
        elif r.type == "reserve":
            avail -= r.amount
            reserved += r.amount
        elif r.type == "spend":
            reserved -= r.amount
            spent += r.amount
        elif r.type == "refund":
            reserved -= r.amount
            avail += r.amount
    acc = await get_account(db, user_id)
    return (avail, reserved, earned, spent) == (
        acc.available, acc.reserved, acc.lifetime_earned, acc.lifetime_spent
    )


@pytest.mark.asyncio
async def test_new_user_starts_at_zero_and_earning_updates_balances(db_env):
    async with db_env() as db:
        user = await _user(db)
        acc = await get_account(db, user.id)
        assert (acc.available, acc.lifetime_earned) == (0, 0)

        tx = await apply_movement(db, user_id=user.id, kind="earn", amount=50, idempotency_key="e1", description="t")
        assert tx.available_after == 50
        assert acc.lifetime_earned == 50
        assert await _ledger_matches_account(db, user.id)


@pytest.mark.asyncio
async def test_duplicate_idempotency_key_is_ignored(db_env):
    async with db_env() as db:
        user = await _user(db)
        await apply_movement(db, user_id=user.id, kind="earn", amount=50, idempotency_key="same", description="t")
        again = await apply_movement(db, user_id=user.id, kind="earn", amount=50, idempotency_key="same", description="t")
        assert again is None
        acc = await get_account(db, user.id)
        assert acc.available == 50
        count = (await db.execute(select(func.count(CreditTransaction.id)))).scalar_one()
        assert count == 1


@pytest.mark.asyncio
async def test_reserve_cannot_exceed_available(db_env):
    async with db_env() as db:
        user = await _user(db)
        await apply_movement(db, user_id=user.id, kind="earn", amount=30, idempotency_key="e", description="t")
        with pytest.raises(InsufficientCredits):
            await apply_movement(db, user_id=user.id, kind="reserve", amount=31, idempotency_key="r", description="t")
        acc = await get_account(db, user.id)
        assert (acc.available, acc.reserved) == (30, 0)


@pytest.mark.asyncio
async def test_reserve_spend_and_refund_paths(db_env):
    async with db_env() as db:
        user = await _user(db)
        await apply_movement(db, user_id=user.id, kind="earn", amount=100, idempotency_key="e", description="t")
        await apply_movement(db, user_id=user.id, kind="reserve", amount=40, idempotency_key="r1", description="t")
        await apply_movement(db, user_id=user.id, kind="reserve", amount=30, idempotency_key="r2", description="t")
        await apply_movement(db, user_id=user.id, kind="spend", amount=40, idempotency_key="s1", description="t")
        await apply_movement(db, user_id=user.id, kind="refund", amount=30, idempotency_key="f2", description="t")
        acc = await get_account(db, user.id)
        assert (acc.available, acc.reserved, acc.lifetime_earned, acc.lifetime_spent) == (60, 0, 100, 40)
        assert await _ledger_matches_account(db, user.id)
        # Nothing left reserved: spending or refunding more must fail loudly.
        with pytest.raises(LedgerError):
            await apply_movement(db, user_id=user.id, kind="refund", amount=1, idempotency_key="f3", description="t")


@pytest.mark.asyncio
async def test_invalid_amounts_are_rejected(db_env):
    async with db_env() as db:
        user = await _user(db)
        for bad in (0, -5):
            with pytest.raises(LedgerError):
                await apply_movement(db, user_id=user.id, kind="earn", amount=bad, idempotency_key=f"b{bad}", description="t")


@pytest.mark.asyncio
async def test_database_rejects_negative_balance(db_env):
    """The CHECK constraint is the last line of defence even if code is bypassed."""
    async with db_env() as db:
        user = await _user(db)
        acc = await get_account(db, user.id)
        acc.available = -1
        with pytest.raises(IntegrityError):
            await db.flush()


@pytest.mark.asyncio
async def test_unlock_at_threshold_is_permanent(db_env):
    async with db_env() as db:
        user = await _user(db)
        await apply_movement(db, user_id=user.id, kind="earn", amount=999, idempotency_key="e1", description="t")
        assert user.borrow_unlocked is False
        await apply_movement(db, user_id=user.id, kind="earn", amount=1, idempotency_key="e2", description="t")
        await db.refresh(user)
        assert user.borrow_unlocked is True
        unlocked_at = user.borrow_unlocked_at

        # Spending below the threshold does not re-lock.
        await apply_movement(db, user_id=user.id, kind="reserve", amount=900, idempotency_key="r", description="t")
        await apply_movement(db, user_id=user.id, kind="spend", amount=900, idempotency_key="s", description="t")
        await db.refresh(user)
        acc = await get_account(db, user.id)
        assert acc.available == 100
        assert user.borrow_unlocked is True
        assert user.borrow_unlocked_at == unlocked_at
