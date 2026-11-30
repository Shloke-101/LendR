"""Backend API tests for auth, nodes, jobs, settings, and points ledger."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models.node import Node
from app.models.points import PointsTransaction
from app.scheduler.dispatcher import scheduler
from app.services.points_service import compute_points_summary, record_transaction_idempotent


async def _register_and_token(client, email: str, password: str = "StrongPass123!") -> tuple[str, str]:
    resp = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": password}
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["access_token"], data["user"]["id"]


@pytest.mark.asyncio
async def test_auth_register_login_and_me(client):
    token, user_id = await _register_and_token(client, "alice@lendr.dev")

    dup = await client.post(
        "/api/v1/auth/register", json={"email": "alice@lendr.dev", "password": "StrongPass123!"}
    )
    assert dup.status_code == 409

    bad_login = await client.post(
        "/api/v1/auth/login", json={"email": "alice@lendr.dev", "password": "wrong"}
    )
    assert bad_login.status_code == 401

    login = await client.post(
        "/api/v1/auth/login", json={"email": "alice@lendr.dev", "password": "StrongPass123!"}
    )
    assert login.status_code == 200
    assert login.json()["user"]["id"] == user_id

    me = await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "alice@lendr.dev"


@pytest.mark.asyncio
async def test_node_registration_heartbeat_and_disconnect(client):
    token, _ = await _register_and_token(client, "nodeowner@lendr.dev")
    headers = {"Authorization": f"Bearer {token}"}

    reg = await client.post(
        "/api/v1/nodes/register",
        headers=headers,
        json={
            "device_name": "workstation-1",
            "operating_system": "Windows 11",
            "cpu_model": "AMD Ryzen 9",
            "cpu_cores": 16,
            "total_ram": 34359738368,
            "available_ram": 17179869184,
            "cpu_usage": 12.5,
            "ram_usage": 50.0,
        },
    )
    assert reg.status_code == 201
    node_id = reg.json()["node"]["id"]
    node_token = reg.json()["node_token"]
    assert node_token.startswith("lnd_")

    hb = await client.post(
        "/api/v1/nodes/heartbeat",
        headers={"X-Node-Token": node_token},
        json={
            "node_id": node_id,
            "available_ram": 16000000000,
            "cpu_usage": 25.0,
            "ram_usage": 53.0,
            "current_workload": "parallel_sum_squares",
        },
    )
    assert hb.status_code == 200
    assert hb.json()["cpu_usage"] == 25.0

    my_nodes = await client.get("/api/v1/nodes/me", headers=headers)
    assert my_nodes.status_code == 200
    assert len(my_nodes.json()) == 1

    all_nodes = await client.get("/api/v1/nodes", headers=headers)
    assert all_nodes.status_code == 200
    assert len(all_nodes.json()) == 1

    disc = await client.post(
        "/api/v1/nodes/disconnect",
        headers={"X-Node-Token": node_token},
        json={"node_id": node_id},
    )
    assert disc.status_code == 200
    assert disc.json()["status"] == "offline"


@pytest.mark.asyncio
async def test_job_creation_splitting_and_cancellation(client):
    token, _ = await _register_and_token(client, "jobuser@lendr.dev")
    headers = {"Authorization": f"Bearer {token}"}

    created = await client.post(
        "/api/v1/jobs",
        headers=headers,
        json={
            "workload_type": "parallel_sum_squares",
            "execution_mode": "platform_earn",
            "input_params": {"start": 1, "end": 100, "chunks": 4},
        },
    )
    assert created.status_code == 201
    job = created.json()
    assert job["total_tasks"] == 4
    assert len(job["tasks"]) == 4
    assert job["tasks"][0]["input_data"] == {
        "workload_type": "parallel_sum_squares",
        "start": 1,
        "end": 25,
    }
    assert job["tasks"][3]["input_data"] == {
        "workload_type": "parallel_sum_squares",
        "start": 76,
        "end": 100,
    }

    listed = await client.get("/api/v1/jobs", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    cancelled = await client.post(f"/api/v1/jobs/{job['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


@pytest.mark.asyncio
async def test_points_ledger_idempotency_and_borrow_unlock(client, db_env):
    token, user_id = await _register_and_token(client, "ledger@lendr.dev")
    headers = {"Authorization": f"Bearer {token}"}

    # Peer borrow blocked before 1,000 lifetime LP
    blocked = await client.post(
        "/api/v1/jobs",
        headers=headers,
        json={
            "workload_type": "parallel_sum_squares",
            "execution_mode": "peer_borrow",
            "input_params": {"start": 1, "end": 100, "chunks": 2},
        },
    )
    assert blocked.status_code == 403

    # Test idempotent reward prevention
    async with db_env() as db:
        tx1, created1 = await record_transaction_idempotent(
            db,
            user_id=user_id,
            transaction_type="reward",
            amount=1000,
            idempotency_key="reward:duplicate-check",
            description="Verified batch",
        )
        tx2, created2 = await record_transaction_idempotent(
            db,
            user_id=user_id,
            transaction_type="reward",
            amount=1000,
            idempotency_key="reward:duplicate-check",
            description="Duplicate attempt",
        )
        await db.commit()
        assert created1 is True
        assert created2 is False
        assert tx1.id == tx2.id

        summary = await compute_points_summary(db, user_id)
        assert summary["lifetime_earned"] == 1000
        assert summary["spendable_balance"] == 1000
        assert summary["borrow_unlocked"] is True

    # Now peer_borrow succeeds and reserves LP
    allowed = await client.post(
        "/api/v1/jobs",
        headers=headers,
        json={
            "workload_type": "parallel_sum_squares",
            "execution_mode": "peer_borrow",
            "input_params": {"start": 1, "end": 100, "chunks": 2},
        },
    )
    assert allowed.status_code == 201
    job_id = allowed.json()["id"]

    bal = await client.get("/api/v1/points/balance", headers=headers)
    assert bal.status_code == 200
    assert bal.json()["reserved_balance"] == 20
    assert bal.json()["spendable_balance"] == 980

    # Cancelling refunds reserved LP
    await client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers)
    bal_after = await client.get("/api/v1/points/balance", headers=headers)
    assert bal_after.json()["reserved_balance"] == 0
    assert bal_after.json()["spendable_balance"] == 1000

    history = await client.get("/api/v1/points/history", headers=headers)
    assert history.status_code == 200
    assert len(history.json()) == 3


@pytest.mark.asyncio
async def test_stale_worker_detection_and_failed_job_no_reward(client, db_env):
    token, user_id = await _register_and_token(client, "stale@lendr.dev")
    headers = {"Authorization": f"Bearer {token}"}

    reg = await client.post(
        "/api/v1/nodes/register",
        headers=headers,
        json={
            "device_name": "stale-box",
            "operating_system": "Linux",
            "cpu_model": "Test CPU",
            "cpu_cores": 4,
            "total_ram": 8_000_000_000,
            "available_ram": 4_000_000_000,
        },
    )
    node_id = reg.json()["node"]["id"]

    async with db_env() as db:
        res = await db.execute(select(Node).where(Node.id == node_id))
        node = res.scalar_one()
        node.last_heartbeat = datetime.now(timezone.utc) - timedelta(seconds=120)
        await db.commit()

    await scheduler.check_timeouts_and_stale_nodes(db_env)

    nodes_after = await client.get("/api/v1/nodes/me", headers=headers)
    assert nodes_after.json()[0]["status"] == "offline"

    # Verify settings endpoints & dashboard summary
    settings_resp = await client.put(
        "/api/v1/settings",
        headers=headers,
        json={
            "max_cpu_percent": 75,
            "max_ram_percent": 65,
            "idle_only_mode": True,
            "start_automatically": False,
            "battery_restrictions": True,
            "temperature_restrictions": True,
        },
    )
    assert settings_resp.status_code == 200
    assert settings_resp.json()["max_cpu_percent"] == 75

    dash = await client.get("/api/v1/dashboard/summary", headers=headers)
    assert dash.status_code == 200
    assert dash.json()["total_devices"] == 1
    assert dash.json()["connected_devices"] == 0

    # Ensure zero reward rows exist
    async with db_env() as db:
        txs = (
            await db.execute(
                select(PointsTransaction).where(PointsTransaction.user_id == user_id)
            )
        ).scalars().all()
        assert len(txs) == 0

