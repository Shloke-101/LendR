"""Real multi-worker distributed execution test over live WebSockets + uvicorn."""

import asyncio
import socket
import sys
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn

# Allow importing worker-agent modules for end-to-end execution test
_WORKER_DIR = str(Path(__file__).resolve().parents[2] / "worker-agent")
if _WORKER_DIR not in sys.path:
    sys.path.insert(0, _WORKER_DIR)

from communication import WorkerCommunicationClient  # noqa: E402
import app.main as main_module  # noqa: E402


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.mark.asyncio
async def test_two_workers_execute_parallel_sum_squares_and_earn_lp(db_env):
    """Connect two real worker clients over WebSockets, split a job, verify sum & LP."""
    _ = db_env
    port = _find_free_port()
    config = uvicorn.Config(
        main_module.app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        lifespan="on",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_http = f"http://127.0.0.1:{port}"
    base_ws = f"ws://127.0.0.1:{port}"

    # Wait for server readiness
    async with httpx.AsyncClient(base_url=base_http, timeout=5.0) as client:
        for _ in range(50):
            try:
                r = await client.get("/health")
                if r.status_code in (200, 503):
                    break
            except Exception:
                await asyncio.sleep(0.1)

        # Register two separate users/workers and one job submitter
        w1 = WorkerCommunicationClient(
            api_url=base_http,
            ws_url=base_ws,
            worker_name="worker-alpha",
            max_cpu_percent=99,
            max_ram_percent=99,
            heartbeat_interval=2,
            limits_from_cli=True,
        )
        w2 = WorkerCommunicationClient(
            api_url=base_http,
            ws_url=base_ws,
            worker_name="worker-beta",
            max_cpu_percent=99,
            max_ram_percent=99,
            heartbeat_interval=2,
            limits_from_cli=True,
        )

        await w1.login_and_register("provider1@lendr.dev", "Password123!")
        await w2.login_and_register("provider2@lendr.dev", "Password123!")

        submitter_reg = await client.post(
            "/api/v1/auth/register",
            json={"email": "submitter@lendr.dev", "password": "Password123!"},
        )
        assert submitter_reg.status_code == 201
        sub_token = submitter_reg.json()["access_token"]

        t1 = asyncio.create_task(w1.run_forever())
        t2 = asyncio.create_task(w2.run_forever())

        try:
            # Wait until both workers are registered in the WS hub
            await asyncio.sleep(0.4)

            job_resp = await client.post(
                "/api/v1/jobs",
                headers={"Authorization": f"Bearer {sub_token}"},
                json={
                    "workload_type": "parallel_sum_squares",
                    "execution_mode": "platform_earn",
                    "input_params": {"start": 1, "end": 50000, "chunks": 4},
                },
            )
            assert job_resp.status_code == 201
            job_id = job_resp.json()["id"]

            # Poll until job finishes
            job_detail = None
            deadline = time.monotonic() + 15.0
            while time.monotonic() < deadline:
                res = await client.get(
                    f"/api/v1/jobs/{job_id}",
                    headers={"Authorization": f"Bearer {sub_token}"},
                )
                job_detail = res.json()
                if job_detail["status"] in ("completed", "failed"):
                    break
                await asyncio.sleep(0.15)

            assert job_detail is not None
            assert job_detail["status"] == "completed", job_detail
            assert job_detail["completed_tasks"] == 4
            assert job_detail["result_data"]["verified"] is True
            assert job_detail["result_data"]["total_sum"] == "41667916675000"

            # Confirm tasks ran across BOTH workers
            assigned_nodes = {t["assigned_node_id"] for t in job_detail["tasks"]}
            assert w1.node_id in assigned_nodes
            assert w2.node_id in assigned_nodes

            # Confirm both provider accounts earned LP according to tasks executed
            p1_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "provider1@lendr.dev", "password": "Password123!"},
            )
            p2_login = await client.post(
                "/api/v1/auth/login",
                json={"email": "provider2@lendr.dev", "password": "Password123!"},
            )
            p1_bal = (
                await client.get(
                    "/api/v1/points/balance",
                    headers={"Authorization": f"Bearer {p1_login.json()['access_token']}"},
                )
            ).json()
            p2_bal = (
                await client.get(
                    "/api/v1/points/balance",
                    headers={"Authorization": f"Bearer {p2_login.json()['access_token']}"},
                )
            ).json()

            assert p1_bal["lifetime_earned"] > 0
            assert p2_bal["lifetime_earned"] > 0
            assert p1_bal["lifetime_earned"] + p2_bal["lifetime_earned"] == 40
        finally:
            w1.stop()
            w2.stop()
            t1.cancel()
            t2.cancel()
            await asyncio.gather(t1, t2, return_exceptions=True)
            await w1.disconnect()
            await w2.disconnect()
            server.should_exit = True
            thread.join(timeout=5)

