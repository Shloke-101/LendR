"""Concurrency attacks on the credit ledger.

These open several database sessions at once, so they bypass the app's in-process
asyncio locks and rely on PostgreSQL row locks, unique keys and CHECK constraints.
They run only with TEST_DATABASE_URL pointing at PostgreSQL (SQLite has no row locks).
"""

import asyncio
import os
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

from app.models.credits import CreditAccount, CreditTransaction
from app.models.job import Job
from app.models.node import Node
from app.models.task import Task
from app.models.user import User
from app.scheduler.dispatcher import CancelError, TaskScheduler
from app.services.credits import InsufficientCredits, apply_movement, get_account
from app.services.workloads import build_task_payloads, closed_form_sum_squares

pytestmark = pytest.mark.skipif(
    not (os.getenv("TEST_DATABASE_URL") or "").startswith("postgresql"),
    reason="needs PostgreSQL (set TEST_DATABASE_URL)",
)


async def _user(factory, email: str, available: int = 0, unlocked: bool = False) -> str:
    async with factory() as db:
        user = User(
            full_name="Concurrency",
            email=email,
            password_hash="x",
            borrow_unlocked_at=datetime.now(timezone.utc) if unlocked else None,
        )
        db.add(user)
        await db.flush()
        db.add(CreditAccount(user_id=user.id, available=0, reserved=0, lifetime_earned=0, lifetime_spent=0))
        await db.flush()
        if available:
            await apply_movement(db, user_id=user.id, kind="earn", amount=available,
                                 idempotency_key=f"seed:{user.id}", description="seed")
        await db.commit()
        return user.id


async def _account(factory, user_id: str) -> CreditAccount:
    async with factory() as db:
        return await get_account(db, user_id)


@pytest.mark.asyncio
async def test_parallel_reservations_never_overspend(db_env):
    uid = await _user(db_env, "spender@example.com", available=100)

    async def reserve(i: int) -> bool:
        async with db_env() as db:
            try:
                await apply_movement(db, user_id=uid, kind="reserve", amount=40,
                                     idempotency_key=f"r{i}", description="race")
                await db.commit()
                return True
            except InsufficientCredits:
                await db.rollback()
                return False

    results = await asyncio.gather(*(reserve(i) for i in range(12)))
    acc = await _account(db_env, uid)
    assert sum(results) == 2  # 2 x 40 fits in 100, a third does not
    assert (acc.available, acc.reserved) == (20, 80)


@pytest.mark.asyncio
async def test_parallel_duplicate_settlement_applies_once(db_env):
    uid = await _user(db_env, "dup@example.com")

    async def earn() -> bool:
        async with db_env() as db:
            tx = await apply_movement(db, user_id=uid, kind="earn", amount=50,
                                      idempotency_key="earn:task:same", description="race")
            await db.commit()
            return tx is not None

    applied = await asyncio.gather(*(earn() for _ in range(10)))
    assert sum(applied) == 1
    acc = await _account(db_env, uid)
    assert (acc.available, acc.lifetime_earned) == (50, 50)
    async with db_env() as db:
        count = (await db.execute(select(func.count(CreditTransaction.id)).where(
            CreditTransaction.idempotency_key == "earn:task:same"))).scalar_one()
    assert count == 1


async def _running_borrow_job(factory, borrower: str, lender: str) -> tuple[str, str, list[str]]:
    """A 4-task borrow job, cost reserved, every task running on the lender's node."""
    async with factory() as db:
        node = Node(user_id=lender, device_name="lender-box", status="busy", is_lending=True,
                    credential_hash="x", cpu_cores=4, total_ram=1, first_connected_at=datetime.now(timezone.utc),
                    last_heartbeat=datetime.now(timezone.utc))
        db.add(node)
        params, inputs = build_task_payloads("parallel_sum_squares", {"start": 1, "end": 4000, "chunks": 4})
        job = Job(user_id=borrower, workload_type="parallel_sum_squares", execution_mode="borrow",
                  status="running", total_tasks=4, input_params=params, credit_cost=40, reward_per_task=10, unit_price=10.0,
                  started_at=datetime.now(timezone.utc))
        db.add(job)
        await db.flush()
        tasks = []
        for i, t_in in enumerate(inputs):
            # price is what dispatch fixes at assignment: 1 unit x 10 credits x 1.0 rate
            t = Task(job_id=job.id, task_index=i, status="running", input_data=t_in, units=1, price=10,
                     assigned_node_id=node.id, assigned_at=datetime.now(timezone.utc))
            db.add(t)
            tasks.append((t, t_in))
        await db.flush()
        await apply_movement(db, user_id=borrower, kind="reserve", amount=40,
                             idempotency_key=f"reserve:job:{job.id}", description="reserve", job_id=job.id)
        await db.commit()
        return job.id, node.id, [(t.id, t_in) for t, t_in in tasks]


@pytest.mark.asyncio
@pytest.mark.parametrize("round_", range(16))
async def test_cancel_racing_completion_never_pays_and_refunds(db_env, round_):
    borrower = await _user(db_env, f"borrower{round_}@example.com", available=100, unlocked=True)
    lender = await _user(db_env, f"lender{round_}@example.com")
    job_id, node_id, tasks = await _running_borrow_job(db_env, borrower, lender)
    # Two schedulers with separate in-process locks, as two API processes would have:
    # only the PostgreSQL row lock on the job can serialise cancel against settlement.
    worker_side, user_side = TaskScheduler(), TaskScheduler()

    async def complete(task_id, t_in):
        out = {"partial_sum": str(closed_form_sum_squares(t_in["start"], t_in["end"])), "duration_ms": 1}
        await worker_side.handle_task_result(db_env, node_id, task_id, out)

    async def cancel():
        # Stagger the cancel so different rounds hit every interleaving: before any
        # result, between results, during verification, and after settlement.
        await asyncio.sleep(round_ * 0.04)
        try:
            await user_side.cancel_job(db_env, job_id, borrower)
        except CancelError:
            pass  # completion won the race

    await asyncio.gather(cancel(), *(complete(tid, t_in) for tid, t_in in tasks))

    async with db_env() as db:
        job = (await db.execute(select(Job).where(Job.id == job_id))).scalar_one()
        types = sorted(
            r for (r,) in (await db.execute(select(CreditTransaction.type).where(
                CreditTransaction.job_id == job_id, CreditTransaction.user_id == borrower))).all()
        )
        lender_paid = (await db.execute(select(func.coalesce(func.sum(CreditTransaction.amount), 0)).where(
            CreditTransaction.job_id == job_id, CreditTransaction.user_id == lender))).scalar_one()
    b = await _account(db_env, borrower)
    assert b.reserved == 0
    if job.status == "completed":
        assert types == ["reserve", "spend"] and lender_paid == 40
        assert (b.available, b.lifetime_spent) == (60, 40)
    else:
        assert job.status == "cancelled"
        assert types == ["refund", "reserve"] and lender_paid == 0
        assert (b.available, b.lifetime_spent) == (100, 0)
