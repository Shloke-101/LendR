"""Peer-to-peer credit flow, declined-task requeue, and spot-check verification tests."""

import asyncio
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from sqlalchemy import select

_WORKER_DIR = str(Path(__file__).resolve().parents[2] / "worker-agent")
if _WORKER_DIR not in sys.path:
    sys.path.insert(0, _WORKER_DIR)

from communication import WorkerCommunicationClient  # noqa: E402

import app.main as main_module  # noqa: E402
from app.models.job import Job  # noqa: E402
from app.models.points import PointsTransaction  # noqa: E402
from app.models.task import Task  # noqa: E402
from app.models.user import User  # noqa: E402
from app.scheduler.dispatcher import scheduler  # noqa: E402
from app.services.workloads import (  # noqa: E402
    build_task_payloads,
    compute_batch_norm_sq,
    compute_benchmark_digest,
    split_lp_cost,
    verify_and_aggregate_job,
)
from app.services.ws_hub import hub  # noqa: E402

PASSWORD = "Password123!"


# --------------------------------------------------------------------------- unit
def test_split_lp_cost_sums_exactly():
    assert split_lp_cost(40, 4) == [10, 10, 10, 10]
    assert split_lp_cost(10, 3) == [4, 3, 3]
    assert sum(split_lp_cost(37, 5)) == 37
    assert split_lp_cost(5, 0) == []


def test_spot_check_rejects_fabricated_benchmark_digest():
    _, tasks = build_task_payloads("cpu_benchmark", {"iterations": 4000, "chunks": 2})
    honest = [
        (t, {"iterations": t["iterations"], "digest": compute_benchmark_digest(t["chunk_index"], t["iterations"])})
        for t in tasks
    ]
    ok = verify_and_aggregate_job("cpu_benchmark", {}, honest, spot_check_index=1)
    assert ok["verified"] is True

    forged = [honest[0], (tasks[1], {"iterations": tasks[1]["iterations"], "digest": "0" * 64})]
    with pytest.raises(ValueError, match="Spot check failed"):
        verify_and_aggregate_job("cpu_benchmark", {}, forged, spot_check_index=1)


def test_spot_check_rejects_fabricated_batch_norm():
    _, tasks = build_task_payloads("batch_numerical", {"vector_size": 1000, "chunks": 2, "seed": 7})
    honest = [
        (t, {"partial_norm_sq": str(compute_batch_norm_sq(t["offset"], t["length"], t["seed"]))})
        for t in tasks
    ]
    assert verify_and_aggregate_job("batch_numerical", {}, honest, spot_check_index=0)["verified"]
    forged = [(tasks[0], {"partial_norm_sq": "123"}), honest[1]]
    with pytest.raises(ValueError, match="Spot check failed"):
        verify_and_aggregate_job("batch_numerical", {}, forged, spot_check_index=0)


# ------------------------------------------------------------------ declined tasks
class _FakeSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, msg: dict) -> None:
        self.sent.append(msg)

    async def close(self, code: int = 1000) -> None:  # pragma: no cover
        pass


async def _register(client, email: str) -> str:
    r = await client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})
    assert r.status_code == 201
    return r.json()["access_token"]


async def _register_node(client, token: str, name: str) -> str:
    r = await client.post(
        "/api/v1/nodes/register",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "device_name": name,
            "operating_system": "Test OS",
            "cpu_model": "Test CPU",
            "cpu_cores": 4,
            "total_ram": 8_000_000_000,
            "available_ram": 4_000_000_000,
        },
    )
    assert r.status_code == 201
    return r.json()["node"]["id"]


async def test_declined_task_requeues_without_retry_and_cools_node(client, db_env):
    token = await _register(client, "decliner@lendr.dev")
    node_a = await _register_node(client, token, "box-a")
    node_b = await _register_node(client, token, "box-b")
    sock_a, sock_b = _FakeSocket(), _FakeSocket()
    await hub.register_worker(node_a, sock_a)
    await hub.register_worker(node_b, sock_b)
    try:
        r = await client.post(
            "/api/v1/jobs",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "workload_type": "parallel_sum_squares",
                "execution_mode": "platform_earn",
                "input_params": {"start": 1, "end": 100, "chunks": 1},
            },
        )
        task_id = r.json()["tasks"][0]["id"]

        await scheduler.dispatch_pending_tasks(db_env)
        first = node_a if sock_a.sent else node_b
        other = node_b if first == node_a else node_a

        await scheduler.handle_task_reject(db_env, first, task_id, "RAM usage too high")
        async with db_env() as db:
            task = (await db.execute(select(Task).where(Task.id == task_id))).scalar_one()
            assert task.status == "pending"
            assert task.retry_count == 0
            assert "Declined" in (task.error_message or "")

        # The declining node is cooling down, so the task goes to the other node.
        await scheduler.dispatch_pending_tasks(db_env)
        async with db_env() as db:
            task = (await db.execute(select(Task).where(Task.id == task_id))).scalar_one()
            assert task.status == "assigned"
            assert task.assigned_node_id == other
    finally:
        scheduler._node_cooldown_until.clear()
        hub._worker_sockets.clear()


# ----------------------------------------------------------- end-to-end P2P credit
def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _worker(base_http: str, base_ws: str, name: str) -> WorkerCommunicationClient:
    return WorkerCommunicationClient(
        api_url=base_http,
        ws_url=base_ws,
        worker_name=name,
        max_cpu_percent=100,
        max_ram_percent=100,
        heartbeat_interval=2,
        limits_from_cli=True,
    )


async def test_peer_borrow_pays_lenders_exactly_and_skips_borrower_nodes(db_env):
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(main_module.app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base_http, base_ws = f"http://127.0.0.1:{port}", f"ws://127.0.0.1:{port}"

    async with httpx.AsyncClient(base_url=base_http, timeout=10.0) as client:
        for _ in range(50):
            try:
                await client.get("/health")
                break
            except Exception:
                await asyncio.sleep(0.1)

        borrower_w = _worker(base_http, base_ws, "borrower-box")
        lender1 = _worker(base_http, base_ws, "lender-one")
        lender2 = _worker(base_http, base_ws, "lender-two")
        await borrower_w.login_and_register("borrower@lendr.dev", PASSWORD)
        await lender1.login_and_register("lender1@lendr.dev", PASSWORD)
        await lender2.login_and_register("lender2@lendr.dev", PASSWORD)

        login = await client.post(
            "/api/v1/auth/login", json={"email": "borrower@lendr.dev", "password": PASSWORD}
        )
        b_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        # Give the borrower 1,000 lifetime LP so peer borrowing is unlocked.
        async with db_env() as db:
            borrower = (
                await db.execute(select(User).where(User.email == "borrower@lendr.dev"))
            ).scalar_one()
            db.add(
                PointsTransaction(
                    user_id=borrower.id,
                    transaction_type="reward",
                    amount=1000,
                    idempotency_key="seed:borrower",
                    description="test seed",
                )
            )
            await db.commit()

        tasks = [
            asyncio.create_task(w.run_forever()) for w in (borrower_w, lender1, lender2)
        ]
        try:
            await asyncio.sleep(0.5)
            job_resp = await client.post(
                "/api/v1/jobs",
                headers=b_headers,
                json={
                    "workload_type": "parallel_sum_squares",
                    "execution_mode": "peer_borrow",
                    "input_params": {"start": 1, "end": 40000, "chunks": 4},
                },
            )
            assert job_resp.status_code == 201, job_resp.text
            job_id = job_resp.json()["id"]
            lp_cost = job_resp.json()["lp_cost"]
            assert lp_cost == 40

            bal = (await client.get("/api/v1/points/balance", headers=b_headers)).json()
            assert bal["reserved_balance"] == 40
            assert bal["spendable_balance"] == 960

            detail = None
            deadline = time.monotonic() + 20.0
            while time.monotonic() < deadline:
                detail = (await client.get(f"/api/v1/jobs/{job_id}", headers=b_headers)).json()
                if detail["status"] in ("completed", "failed"):
                    break
                await asyncio.sleep(0.2)
            assert detail is not None and detail["status"] == "completed", detail

            ran_on = {t["assigned_node_id"] for t in detail["tasks"]}
            assert borrower_w.node_id not in ran_on
            assert ran_on <= {lender1.node_id, lender2.node_id}

            bal = (await client.get("/api/v1/points/balance", headers=b_headers)).json()
            assert bal["reserved_balance"] == 0
            assert bal["lifetime_spent"] == 40
            assert bal["spendable_balance"] == 960

            async with db_env() as db:
                rewards = (
                    await db.execute(
                        select(PointsTransaction).where(
                            PointsTransaction.job_id == job_id,
                            PointsTransaction.transaction_type == "reward",
                        )
                    )
                ).scalars().all()
                assert sum(r.amount for r in rewards) == lp_cost
                assert borrower.id not in {r.user_id for r in rewards}
                job = (await db.execute(select(Job).where(Job.id == job_id))).scalar_one()
                assert job.lp_reward_per_task == 10
        finally:
            for w in (borrower_w, lender1, lender2):
                w.stop()
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            server.should_exit = True
            thread.join(timeout=5)


async def test_concurrent_final_results_still_finalize_job(client, db_env):
    """Regression: the last two chunks finishing at once must not strand the job."""
    from app.services.workloads import closed_form_sum_squares

    token = await _register(client, "racer@lendr.dev")
    node_a = await _register_node(client, token, "race-a")
    node_b = await _register_node(client, token, "race-b")
    await hub.register_worker(node_a, _FakeSocket())
    await hub.register_worker(node_b, _FakeSocket())
    try:
        r = await client.post(
            "/api/v1/jobs",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "workload_type": "parallel_sum_squares",
                "execution_mode": "platform_earn",
                "input_params": {"start": 1, "end": 1000, "chunks": 2},
            },
        )
        job_id = r.json()["id"]
        await scheduler.dispatch_pending_tasks(db_env)
        async with db_env() as db:
            tasks = (await db.execute(select(Task).where(Task.job_id == job_id))).scalars().all()
        assert {t.status for t in tasks} == {"assigned"}

        await asyncio.gather(
            *[
                scheduler.handle_task_result(
                    db_env,
                    t.assigned_node_id,
                    t.id,
                    {"partial_sum": str(closed_form_sum_squares(t.input_data["start"], t.input_data["end"]))},
                )
                for t in tasks
            ]
        )
        async with db_env() as db:
            job = (await db.execute(select(Job).where(Job.id == job_id))).scalar_one()
            assert job.status == "completed"
            rewards = (
                await db.execute(
                    select(PointsTransaction).where(PointsTransaction.job_id == job_id)
                )
            ).scalars().all()
            assert sum(r.amount for r in rewards) == 20
    finally:
        hub._worker_sockets.clear()
