"""Device tiers cap listing prices; contribution earnings are capped per day."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models.credits import CreditAccount, CreditTransaction
from app.models.job import Job
from app.models.node import Node
from app.models.notification import Notification
from app.models.task import Task
from app.models.user import User
from app.scheduler.dispatcher import TaskScheduler
from app.services.credits import apply_movement, contribution_earned, get_account
from app.services.pricing import tier_for
from app.services.workloads import build_task_payloads, closed_form_sum_squares
from app.services.ws_hub import hub

GB = 1024**3
PASSWORD = "Password123"

BASIC_HW = {"operating_system": "Linux", "cpu_model": "Old CPU", "cpu_cores": 2,
            "total_ram": 4 * GB, "available_ram": 2 * GB}
HIGH_END_HW = {"operating_system": "Linux", "cpu_model": "Big CPU", "cpu_cores": 16,
               "total_ram": 32 * GB, "available_ram": 20 * GB, "gpu_info": "NVIDIA RTX",
               "capabilities": ["python", "numpy", "gpu"]}


# ------------------------------------------------------------------ tiers
@pytest.mark.parametrize(
    ("threads", "ram_gb", "gpu", "tier"),
    [
        (0, 0, False, "basic"),          # never connected
        (2, 4, False, "basic"),
        (4, 8, False, "standard"),       # 1 + 1 points
        (8, 15.8, False, "performance"),  # "16 GB" reports a little under 16 GiB
        (4, 8, True, "performance"),     # a GPU is worth two points
        (8, 16, True, "high_end"),
        (16, 32, False, "high_end"),
    ],
)
def test_tier_from_hardware(threads, ram_gb, gpu, tier):
    assert tier_for(threads, int(ram_gb * GB), gpu).id == tier


def test_tiers_raise_caps_monotonically():
    caps = [tier_for(*hw) for hw in [(2, 4 * GB, False), (4, 8 * GB, False), (8, 16 * GB, False), (16, 32 * GB, True)]]
    rates = [t.max_rate_multiplier for t in caps]
    hourly = [t.max_hourly_rate for t in caps]
    assert rates == sorted(rates) and len(set(rates)) == 4
    assert hourly == sorted(hourly) and len(set(hourly)) == 4
    assert caps[-1].max_rate_multiplier == 3.0  # the Priority tier's ceiling


# ------------------------------------------------------------------ listing caps over HTTP
async def _owner_with_machine(client, hw):
    r = await client.post("/api/v1/auth/register", json={
        "full_name": "Owner Example", "email": "owner@example.com",
        "password": PASSWORD, "confirm_password": PASSWORD})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    data = (await client.post("/api/v1/machines", json={"name": "Box"}, headers=headers)).json()
    key, mid = data["connect_key"], data["machine"]["id"]
    assert (await client.post("/api/v1/workers/connect", headers={"X-Worker-Key": key}, json=hw)).status_code == 200
    return headers, key, mid


def _listing(rate, hourly=None):
    return {"rate_multiplier": rate, "hourly_rate": hourly, "visibility": "public", "accepted_workloads": None}


@pytest.mark.asyncio
async def test_basic_machine_cannot_list_above_its_tier(client):
    headers, _, mid = await _owner_with_machine(client, BASIC_HW)
    m = (await client.get(f"/api/v1/machines/{mid}", headers=headers)).json()
    assert (m["device_tier"], m["max_rate_multiplier"], m["max_hourly_rate"]) == ("basic", 1.0, 60)

    too_high = await client.put(f"/api/v1/machines/{mid}/listing", headers=headers, json=_listing(1.5))
    assert too_high.status_code == 422
    assert "Basic" in too_high.json()["detail"] and "1x" in too_high.json()["detail"]

    too_dear = await client.put(f"/api/v1/machines/{mid}/listing", headers=headers, json=_listing(1.0, hourly=61))
    assert too_dear.status_code == 422

    ok = await client.put(f"/api/v1/machines/{mid}/listing", headers=headers, json=_listing(1.0, hourly=60))
    assert ok.status_code == 200
    assert (ok.json()["rate_multiplier"], ok.json()["hourly_rate"]) == (1.0, 60)


@pytest.mark.asyncio
async def test_no_machine_can_list_above_the_top_tier(client):
    headers, _, mid = await _owner_with_machine(client, HIGH_END_HW)
    assert (await client.put(f"/api/v1/machines/{mid}/listing", headers=headers, json=_listing(3.0, 1000))).status_code == 200
    assert (await client.put(f"/api/v1/machines/{mid}/listing", headers=headers, json=_listing(3.5))).status_code == 422
    assert (await client.put(f"/api/v1/machines/{mid}/listing", headers=headers, json=_listing(1.0, 1001))).status_code == 422


@pytest.mark.asyncio
async def test_downgraded_hardware_lowers_the_listing(client, db_env):
    headers, key, mid = await _owner_with_machine(client, HIGH_END_HW)
    r = await client.put(f"/api/v1/machines/{mid}/listing", headers=headers, json=_listing(2.5, 800))
    assert r.status_code == 200

    # The same key now reports a much weaker machine.
    assert (await client.post("/api/v1/workers/connect", headers={"X-Worker-Key": key}, json=BASIC_HW)).status_code == 200
    m = (await client.get(f"/api/v1/machines/{mid}", headers=headers)).json()
    assert m["device_tier"] == "basic"
    assert (m["rate_multiplier"], m["hourly_rate"]) == (1.0, 60)
    async with db_env() as db:
        kinds = (await db.execute(select(Notification.kind))).scalars().all()
    assert "listing_lowered" in kinds


@pytest.mark.asyncio
async def test_marketplace_shows_the_tier(client, db_env):
    headers, _, mid = await _owner_with_machine(client, HIGH_END_HW)
    async with db_env() as db:  # as if the worker's socket had opened
        node = await db.get(Node, mid)
        node.first_connected_at = datetime.now(timezone.utc)
        await db.commit()
    hub._worker_sockets[mid] = object()
    try:
        detail = (await client.get(f"/api/v1/marketplace/machines/{mid}", headers=headers)).json()
        assert (detail["device_tier"], detail["device_tier_label"]) == ("high_end", "High-end")
    finally:
        hub._worker_sockets.pop(mid, None)


# ------------------------------------------------------------------ daily contribution cap
async def _lender(factory) -> tuple[str, str]:
    async with factory() as db:
        user = User(full_name="Lender", email="lender@example.com", password_hash="x")
        db.add(user)
        await db.flush()
        db.add(CreditAccount(user_id=user.id, available=0, reserved=0, lifetime_earned=0, lifetime_spent=0))
        node = Node(user_id=user.id, device_name="box", status="online", is_lending=True, credential_hash="x",
                    cpu_cores=4, total_ram=8 * GB, first_connected_at=datetime.now(timezone.utc),
                    last_heartbeat=datetime.now(timezone.utc))
        db.add(node)
        await db.commit()
        return user.id, node.id


async def _platform_earnings(factory, user_id: str, node_id: str, amount: int, *, age: timedelta = timedelta()):
    """Record an already-settled contribution job that paid ``amount``."""
    async with factory() as db:
        job = Job(user_id=None, target_node_id=node_id, workload_type="parallel_sum_squares",
                  execution_mode="platform", status="completed", total_tasks=1, input_params={},
                  reward_per_task=amount)
        db.add(job)
        await db.flush()
        tx = await apply_movement(db, user_id=user_id, kind="earn", amount=amount,
                                  idempotency_key=f"earn:test:{job.id}", description="earlier", job_id=job.id)
        tx.created_at = datetime.now(timezone.utc) - age
        await db.commit()


async def _running_platform_task(factory, node_id: str, reward: int) -> tuple[str, dict]:
    async with factory() as db:
        params, inputs = build_task_payloads("parallel_sum_squares", {"start": 1, "end": 1000, "chunks": 1})
        job = Job(user_id=None, target_node_id=node_id, workload_type="parallel_sum_squares",
                  execution_mode="platform", status="running", total_tasks=1, input_params=params,
                  reward_per_task=reward, started_at=datetime.now(timezone.utc))
        db.add(job)
        await db.flush()
        task = Task(job_id=job.id, task_index=0, status="running", input_data=inputs[0], units=1,
                    price=reward, assigned_node_id=node_id, assigned_at=datetime.now(timezone.utc))
        db.add(task)
        await db.commit()
        return task.id, inputs[0]


async def _complete(factory, node_id, task_id, t_in):
    out = {"partial_sum": str(closed_form_sum_squares(t_in["start"], t_in["end"])), "duration_ms": 1}
    await TaskScheduler().handle_task_result(factory, node_id, task_id, out)


@pytest.mark.asyncio
async def test_contribution_reward_stops_at_the_daily_cap(db_env):
    cap = get_settings().platform_daily_earn_cap
    uid, nid = await _lender(db_env)
    await _platform_earnings(db_env, uid, nid, cap - 20)

    task_id, t_in = await _running_platform_task(db_env, nid, reward=50)
    await _complete(db_env, nid, task_id, t_in)
    async with db_env() as db:
        assert (await get_account(db, uid)).available == cap  # paid 20 of 50
        assert (await db.get(Task, task_id)).price == 20
        assert (await contribution_earned(db, {uid}))[uid] == cap

    # At the cap: a verified task pays nothing and writes no ledger row.
    task_id, t_in = await _running_platform_task(db_env, nid, reward=50)
    await _complete(db_env, nid, task_id, t_in)
    async with db_env() as db:
        assert (await get_account(db, uid)).available == cap
        rows = (await db.execute(select(func.count(CreditTransaction.id)).where(CreditTransaction.task_id == task_id))).scalar_one()
        assert rows == 0


@pytest.mark.asyncio
async def test_earnings_older_than_a_day_do_not_count(db_env):
    cap = get_settings().platform_daily_earn_cap
    uid, nid = await _lender(db_env)
    await _platform_earnings(db_env, uid, nid, cap, age=timedelta(hours=25))
    task_id, t_in = await _running_platform_task(db_env, nid, reward=50)
    await _complete(db_env, nid, task_id, t_in)
    async with db_env() as db:
        assert (await get_account(db, uid)).available == cap + 50


@pytest.mark.asyncio
async def test_borrower_payments_are_not_capped(db_env):
    """Credits paid by borrowers are transfers, so they don't count toward the cap."""
    cap = get_settings().platform_daily_earn_cap
    uid, nid = await _lender(db_env)
    async with db_env() as db:
        job = Job(user_id=uid, workload_type="parallel_sum_squares", execution_mode="borrow",
                  status="completed", total_tasks=1, input_params={})
        db.add(job)
        await db.flush()
        await apply_movement(db, user_id=uid, kind="earn", amount=cap * 3,
                             idempotency_key="earn:test:borrow", description="borrowed", job_id=job.id)
        await db.commit()
        assert (await contribution_earned(db, {uid}))[uid] == 0


@pytest.mark.asyncio
async def test_no_contribution_tasks_once_the_cap_is_reached(db_env):
    cap = get_settings().platform_daily_earn_cap
    uid, nid = await _lender(db_env)
    sched = TaskScheduler()
    sched.platform_task_interval = 0
    hub._worker_sockets[nid] = object()
    try:
        await _platform_earnings(db_env, uid, nid, cap)
        assert await sched.generate_platform_tasks(db_env) == 0

        # The day rolls over: tasks resume.
        async with db_env() as db:
            for tx in (await db.execute(select(CreditTransaction))).scalars():
                tx.created_at = datetime.now(timezone.utc) - timedelta(hours=25)
            await db.commit()
        assert await sched.generate_platform_tasks(db_env) == 1
    finally:
        hub._worker_sockets.pop(nid, None)
