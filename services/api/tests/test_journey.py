"""End-to-end user journey over a real HTTP server and real worker agents (WebSockets).

Covers the MVP acceptance tests:
 1 registration  2 resource contribution  3 marketplace visibility  4 credit earning
 5 1,000-credit unlock  6 borrowing  7 failure handling + refund without duplicates
"""

import asyncio
import json
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

_WORKER_DIR = str(Path(__file__).resolve().parents[2] / "worker-agent")
if _WORKER_DIR not in sys.path:
    sys.path.insert(0, _WORKER_DIR)

from communication import WorkerCommunicationClient  # noqa: E402

import app.main as main_module  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.scheduler.dispatcher import scheduler  # noqa: E402

PASSWORD = "Password123"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class FailingWorker(WorkerCommunicationClient):
    """A worker whose tasks always error, to exercise failure handling."""

    async def _run_task(self, ws, msg, on_event):
        await ws.send(json.dumps({"type": "task_started", "task_id": msg["task_id"]}))
        await ws.send(json.dumps({"type": "task_error", "task_id": msg["task_id"], "error": "simulated crash"}))


async def wait_for(fn, timeout=20.0, interval=0.15, what="condition"):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = await fn()
        if last:
            return last
        await asyncio.sleep(interval)
    raise AssertionError(f"Timed out waiting for {what}; last value: {last!r}")


@pytest.mark.asyncio
async def test_full_mvp_journey(db_env):
    _ = db_env
    cfg = get_settings()
    saved = (cfg.platform_reward_per_task, cfg.platform_task_span, scheduler.platform_task_interval, scheduler.max_retries)
    cfg.platform_reward_per_task = 250  # 4 verified tasks reach the 1,000 threshold
    cfg.platform_task_span = 50_000
    scheduler.platform_task_interval = 0

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(main_module.app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    workers: list[tuple[WorkerCommunicationClient, asyncio.Task]] = []

    async def start_worker(key: str, cls=WorkerCommunicationClient):
        w = cls(api_url=base, connect_key=key, max_cpu_percent=100, max_ram_percent=100, limits_from_cli=True)
        await w.connect()
        t = asyncio.create_task(w.run_forever())
        workers.append((w, t))
        return w, t

    async def stop_worker(w, t):
        w.stop()
        t.cancel()
        await asyncio.gather(t, return_exceptions=True)
        await w.disconnect()

    try:
        async with httpx.AsyncClient(base_url=base, timeout=10.0) as c:
            for _ in range(100):
                try:
                    await c.get("/health")
                    break
                except Exception:
                    await asyncio.sleep(0.1)

            # ---------------- TEST 1: registration + authentication
            async def register(name, email):
                r = await c.post("/api/v1/auth/register", json={
                    "full_name": name, "email": email, "password": PASSWORD, "confirm_password": PASSWORD})
                assert r.status_code == 201, r.text
                login = await c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
                assert login.status_code == 200
                return {"Authorization": f"Bearer {login.json()['access_token']}"}

            A = await register("User A", "a@example.com")
            B = await register("User B", "b@example.com")
            assert (await c.get("/api/v1/users/me", headers=A)).json()["lifetime_earned"] == 0

            # ---------------- TEST 2: resource contribution
            created = (await c.post("/api/v1/machines", json={"name": "A-workstation"}, headers=A)).json()
            a_machine, a_key = created["machine"], created["connect_key"]
            assert a_machine["status"] == "offline"

            async def a_status():
                return (await c.get(f"/api/v1/machines/{a_machine['id']}", headers=A)).json()

            wa, ta = await start_worker(a_key)
            m = await wait_for(lambda: _connected(a_status), what="A's machine to come online")
            assert m["status"] == "paused" and m["is_sharing"] is False  # online, NOT sharing
            assert m["cpu_cores"] >= 1 and m["total_ram"] > 0 and m["last_heartbeat"]

            # Online but not sharing: never listed in the marketplace, earns nothing.
            assert (await c.get("/api/v1/marketplace/machines", headers=B)).json() == []

            r = await c.post(f"/api/v1/machines/{a_machine['id']}/sharing", json={"is_sharing": True}, headers=A)
            assert r.json()["is_sharing"] is True

            # ---------------- TEST 3: marketplace visibility
            async def b_market():
                return (await c.get("/api/v1/marketplace/machines", headers=B)).json()

            listing = await wait_for(b_market, what="A's machine in B's marketplace")
            assert len(listing) == 1
            entry = listing[0]
            assert entry["id"] == a_machine["id"]
            assert entry["public_id"] == a_machine["public_id"]
            assert entry["cpu_cores"] == m["cpu_cores"] and entry["total_ram"] == m["total_ram"]
            assert entry["credits_per_task"] == cfg.borrow_credits_per_task
            dumped = json.dumps(entry)
            assert "A-workstation" not in dumped and "a@example.com" not in dumped and "User A" not in dumped
            detail = (await c.get(f"/api/v1/marketplace/machines/{a_machine['id']}", headers=B)).json()
            assert detail["listed"] is True
            # A does not see its own machine as borrowable by default.
            assert (await c.get("/api/v1/marketplace/machines", headers=A)).json() == []

            # ---------------- TEST 4 + 5: earning credits and the 1,000-credit unlock
            async def a_unlocked():
                s = (await c.get("/api/v1/credits/summary", headers=A)).json()
                return s if s["borrow_unlocked"] else None

            summary = await wait_for(a_unlocked, timeout=40, what="A to earn 1,000 credits")
            assert summary["lifetime_earned"] >= 1000
            txs = (await c.get("/api/v1/credits/transactions?type=earn", headers=A)).json()
            assert txs["total"] >= 4
            first = txs["items"][-1]
            assert first["type"] == "earn" and first["available_change"] == 250
            assert first["machine_name"] == "A-workstation"
            assert "verified" in first["description"]
            machine_after = await a_status()
            assert machine_after["tasks_completed"] >= 4 and machine_after["credits_earned"] >= 1000
            notes = (await c.get("/api/v1/notifications", headers=A)).json()
            assert any(n["kind"] == "unlock" for n in notes)
            # Unlock persists in the profile.
            assert (await c.get("/api/v1/users/me", headers=A)).json()["borrow_unlocked"] is True

            # B has earned nothing and still cannot borrow.
            r = await c.post("/api/v1/jobs", json={"workload_type": "cpu_benchmark", "input_params": {}}, headers=B)
            assert r.status_code == 403

            # ---------------- TEST 6: borrowing from a peer
            b_created = (await c.post("/api/v1/machines", json={"name": "B-laptop"}, headers=B)).json()
            b_machine = b_created["machine"]
            wb, tb = await start_worker(b_created["connect_key"])
            await c.post(f"/api/v1/machines/{b_machine['id']}/sharing", json={"is_sharing": True}, headers=B)
            try:
                await wait_for(lambda: _listed_for(c, A, b_machine["id"]), what="B's machine listed for A")
            except AssertionError:
                state = (await c.get(f"/api/v1/machines/{b_machine['id']}", headers=B)).json()
                raise AssertionError(f"B machine not listed: {state}")

            job = await c.post("/api/v1/jobs", headers=A, json={
                "workload_type": "parallel_sum_squares",
                "input_params": {"start": 1, "end": 200000, "chunks": 4},
            })
            assert job.status_code == 201, job.text
            job = job.json()
            assert job["credit_cost"] == 4 * cfg.borrow_credits_per_task
            reserved = (await c.get("/api/v1/credits/transactions?type=reserve", headers=A)).json()["items"]
            assert reserved[0]["job_id"] == job["id"] and reserved[0]["available_change"] == -job["credit_cost"]

            done = await wait_for(lambda: _job_done(c, A, job["id"]), timeout=30, what="borrowed job to finish")
            assert done["status"] == "completed", done
            assert done["result_data"]["verified"] is True
            assert done["result_data"]["total_sum"] == str(200000 * 200001 * 400001 // 6)
            # Ran only on the peer's machine, never the borrower's own.
            assert done["assigned_machines"] == [b_machine["public_id"]]
            assert done["duration_seconds"] is not None

            a_job_tx = await _job_tx(c, A, job["id"])
            assert sorted(t["type"] for t in a_job_tx) == ["reserve", "spend"]
            b_peer = await _peer_earnings(c, B)
            assert b_peer == job["credit_cost"]  # lender paid exactly the cost
            # Other people's job ids are not exposed in a lender's history.
            assert all(t["job_id"] is None for t in (await c.get("/api/v1/credits/transactions", headers=B)).json()["items"])
            a_now = (await c.get("/api/v1/credits/summary", headers=A)).json()
            assert a_now["reserved"] == 0 and a_now["lifetime_spent"] == job["credit_cost"]

            # Targeted borrow of a specific marketplace machine.
            tjob = (await c.post("/api/v1/jobs", headers=A, json={
                "workload_type": "cpu_benchmark", "input_params": {"iterations": 4000, "chunks": 2},
                "target_machine_id": b_machine["id"]})).json()
            tdone = await wait_for(lambda: _job_done(c, A, tjob["id"]), timeout=30, what="targeted job")
            assert tdone["status"] == "completed" and tdone["assigned_machines"] == [b_machine["public_id"]]
            own = await c.post("/api/v1/jobs", headers=A, json={
                "workload_type": "cpu_benchmark", "input_params": {}, "target_machine_id": a_machine["id"]})
            assert own.status_code == 400

            # ---------------- TEST 7: failure handling and refunds
            await stop_worker(wb, tb)
            await wait_for(lambda: _not_listed_for(c, A, b_machine["id"]), what="B offline")
            scheduler.max_retries = 0
            bad, tbad = await start_worker(b_created["connect_key"], cls=FailingWorker)
            await wait_for(lambda: _listed_for(c, A, b_machine["id"]), what="failing B machine listed")

            before = (await c.get("/api/v1/credits/summary", headers=A)).json()
            b_peer_before = await _peer_earnings(c, B)
            fjob = (await c.post("/api/v1/jobs", headers=A, json={
                "workload_type": "batch_numerical", "input_params": {"vector_size": 1000, "chunks": 2},
                "target_machine_id": b_machine["id"]})).json()
            fdone = await wait_for(lambda: _job_done(c, A, fjob["id"]), timeout=30, what="job to fail")
            assert fdone["status"] == "failed"
            assert "simulated crash" in fdone["error_message"]

            ftx = await _job_tx(c, A, fjob["id"])
            assert sorted(t["type"] for t in ftx) == ["refund", "reserve"]  # exactly one refund
            assert await _peer_earnings(c, B) == b_peer_before  # failed work earns nothing
            after = (await c.get("/api/v1/credits/summary", headers=A)).json()
            assert after["reserved"] == 0
            assert after["lifetime_spent"] == before["lifetime_spent"]
            # Cancelling a finished job is refused and creates no second refund.
            again = await c.post(f"/api/v1/jobs/{fjob['id']}/cancel", headers=A)
            assert again.status_code == 409
            assert len(await _job_tx(c, A, fjob["id"])) == 2

            # Cancellation of a queued job refunds once.
            await stop_worker(bad, tbad)
            await wait_for(lambda: _not_listed_for(c, A, b_machine["id"]), what="B offline again")
            qjob = (await c.post("/api/v1/jobs", headers=A, json={
                "workload_type": "cpu_benchmark", "input_params": {"iterations": 4000, "chunks": 2}})).json()
            assert qjob["status"] == "pending"  # no peer online: stays queued
            cancel = await c.post(f"/api/v1/jobs/{qjob['id']}/cancel", headers=A)
            assert cancel.json()["status"] == "cancelled"
            assert sorted(t["type"] for t in await _job_tx(c, A, qjob["id"])) == ["refund", "reserve"]
            assert (await c.post(f"/api/v1/jobs/{qjob['id']}/cancel", headers=A)).status_code == 409

            # ---------------- offline machines disappear from the marketplace
            await stop_worker(wa, ta)
            await wait_for(lambda: _not_listed_for(c, B, a_machine["id"]), what="A's machine delisted")
            assert (await a_status())["status"] == "offline"
            assert (await c.get(f"/api/v1/marketplace/machines/{a_machine['id']}", headers=B)).json()["listed"] is False

            # Unlock persists after going offline and spending.
            assert (await c.get("/api/v1/credits/summary", headers=A)).json()["borrow_unlocked"] is True

            stats = (await c.get("/api/v1/network/stats", headers=B)).json()
            assert stats["connected_machines"] == 0
            assert stats["recent_completed"]
    finally:
        for w, t in workers:
            w.stop()
            t.cancel()
        await asyncio.gather(*(t for _, t in workers), return_exceptions=True)
        cfg.platform_reward_per_task, cfg.platform_task_span, scheduler.platform_task_interval, scheduler.max_retries = saved
        server.should_exit = True
        thread.join(timeout=5)


async def _connected(status_fn):
    m = await status_fn()
    return m if m["connected"] else None


async def _listed_for(c, headers, machine_id):
    rows = (await c.get("/api/v1/marketplace/machines", headers=headers)).json()
    return any(r["id"] == machine_id for r in rows)


async def _not_listed_for(c, headers, machine_id):
    return not await _listed_for(c, headers, machine_id)


async def _job_done(c, headers, job_id):
    j = (await c.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()
    return j if j["status"] in ("completed", "failed", "cancelled") else None


async def _job_tx(c, headers, job_id):
    items = (await c.get("/api/v1/credits/transactions?limit=200", headers=headers)).json()["items"]
    return [t for t in items if t["job_id"] == job_id]


async def _peer_earnings(c, headers):
    items = (await c.get("/api/v1/credits/transactions?type=earn&limit=200", headers=headers)).json()["items"]
    return sum(t["amount"] for t in items if "borrowed by a peer" in t["description"])
