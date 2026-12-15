"""End to end: file-based workloads over a real server and real worker agents.

A borrower uploads inputs and runs image batches, video encoding, an ML sweep and
distributed ML training on two lenders' machines. Checks phases, verification,
result downloads, owner pricing (partial refunds), rentals and friend circles.
"""

import asyncio
import csv
import io
import sys
import threading
import zipfile
from pathlib import Path

import httpx
import numpy as np
import pytest
import uvicorn

_WORKER_DIR = str(Path(__file__).resolve().parents[2] / "worker-agent")
if _WORKER_DIR not in sys.path:
    sys.path.insert(0, _WORKER_DIR)

from communication import WorkerCommunicationClient  # noqa: E402
from sandbox import native_ffmpeg, run_tool  # noqa: E402

import app.main as main_module  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.scheduler.dispatcher import scheduler  # noqa: E402
from app.services.credits import apply_movement  # noqa: E402
from tests.test_journey import PASSWORD, _free_port, wait_for  # noqa: E402


def _image_zip(n: int) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(n):
            img = io.BytesIO()
            Image.new("RGB", (300 + i, 200), (i * 8 % 255, 100, 200)).save(img, "PNG")
            zf.writestr(f"photos/img-{i:02d}.png", img.getvalue())
    return buf.getvalue()


def _csv(rows: int) -> bytes:
    rng = np.random.default_rng(3)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["a", "b", "c", "label"])
    for _ in range(rows):
        a, b, c = rng.standard_normal(3)
        w.writerow([f"{a:.4f}", f"{b:.4f}", f"{c:.4f}", "yes" if a + 0.5 * b > 0 else "no"])
    return out.getvalue().encode()


@pytest.mark.asyncio
async def test_file_workloads_end_to_end(db_env, tmp_path):
    session_factory = db_env
    cfg = get_settings()
    saved = (cfg.storage_dir, cfg.platform_tasks_enabled, scheduler.platform_tasks_enabled)
    cfg.storage_dir = str(tmp_path / "storage")
    cfg.platform_tasks_enabled = False
    scheduler.platform_tasks_enabled = False

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(main_module.app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    workers: list[tuple[WorkerCommunicationClient, asyncio.Task]] = []

    try:
        async with httpx.AsyncClient(base_url=base, timeout=30.0) as c:
            for _ in range(100):
                try:
                    await c.get("/health")
                    break
                except Exception:
                    await asyncio.sleep(0.1)

            async def user(name):
                r = await c.post("/api/v1/auth/register", json={"full_name": name, "email": f"{name.lower()}@x.io",
                                                                "password": PASSWORD, "confirm_password": PASSWORD})
                assert r.status_code == 201, r.text
                return r.json()["user"]["id"], {"Authorization": f"Bearer {r.json()['access_token']}"}

            a_id, A = await user("Asha")
            _, B = await user("Bilal")
            _, C = await user("Chen")

            # Give the borrower credits (and the unlock) directly.
            async with session_factory() as db:
                await apply_movement(db, user_id=a_id, kind="earn", amount=50_000, idempotency_key="test:grant", description="grant")
                await db.commit()

            async def machine(headers, name, rate, hourly=None):
                r = (await c.post("/api/v1/machines", json={"name": name}, headers=headers)).json()
                m, key = r["machine"], r["connect_key"]
                w = WorkerCommunicationClient(api_url=base, connect_key=key, max_cpu_percent=100, max_ram_percent=100, limits_from_cli=True)
                await w.connect()
                workers.append((w, asyncio.create_task(w.run_forever())))
                await wait_for(lambda: _connected(c, headers, m["id"]), what=f"{name} online")
                r = await c.put(f"/api/v1/machines/{m['id']}/listing", headers=headers, json={
                    "rate_multiplier": rate, "hourly_rate": hourly, "visibility": "public", "accepted_workloads": None})
                assert r.status_code == 200, r.text
                assert (await c.post(f"/api/v1/machines/{m['id']}/sharing", json={"is_sharing": True}, headers=headers)).status_code == 200
                return m

            mb = await machine(B, "bilal-pc", 0.5, hourly=60)
            mc = await machine(C, "chen-pc", 1.0)
            caps = (await c.get(f"/api/v1/machines/{mb['id']}", headers=B)).json()["capabilities"]
            assert {"numpy", "pillow"} <= set(caps)

            catalog = {w["workload_type"]: w for w in (await c.get("/api/v1/marketplace/workloads", headers=A)).json()}
            assert catalog["image_batch"]["machines_available"] == 2

            async def upload(name, data):
                r = await c.post("/api/v1/assets", headers=A, files={"file": (name, data)})
                assert r.status_code == 201, r.text
                return r.json()["id"]

            async def run_job(body, timeout=90):
                q = await c.post("/api/v1/jobs/quote", headers=A, json=body)
                assert q.status_code == 200, q.text
                r = await c.post("/api/v1/jobs", headers=A, json=body)
                assert r.status_code == 201, r.text
                job = r.json()
                assert job["credit_cost"] == q.json()["reserved_cost"]
                done = await wait_for(lambda: _job_done(c, A, job["id"]), timeout=timeout, what=f"{body['workload_type']} job")
                assert done["status"] == "completed", (done["error_message"], done["tasks"][-3:])
                outputs = (await c.get(f"/api/v1/jobs/{job['id']}/outputs", headers=A)).json()
                return done, outputs

            # ---- image batch: 30 images, 3 tasks; cheap mode prefers Bilal's 0.5x machine
            asset = await upload("photos.zip", _image_zip(30))
            job, outputs = await run_job({"workload_type": "image_batch", "asset_id": asset, "title": "Catalogue",
                                          "input_params": {"max_size": 128, "format": "webp", "images_per_task": 10},
                                          "max_rate": 1.0, "speed": "cheap"})
            assert job["total_tasks"] == 3 and job["result_data"]["images"] == 30
            result = next(o for o in outputs if o["kind"] == "result")
            assert any(o["kind"] == "preview" for o in outputs)
            zbytes = (await c.get(result["url"])).content
            with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
                assert len(zf.namelist()) == 30 and all(n.endswith(".webp") for n in zf.namelist())
            # Settlement: spent = sum of task prices, the rest refunded.
            assert job["credit_spent"] == sum(t["price"] for t in job["tasks"]) <= job["credit_cost"]
            txs = [t for t in (await c.get("/api/v1/credits/transactions?limit=200", headers=A)).json()["items"] if t["job_id"] == job["id"]]
            kinds = sorted(t["type"] for t in txs)
            assert kinds in (["reserve", "spend"], ["refund", "reserve", "spend"])

            # ---- ML sweep: 4 configurations, scored on the hidden validation set
            data = await upload("data.csv", _csv(400))
            job, outputs = await run_job({"workload_type": "ml_sweep", "asset_id": data, "input_params": {
                "learning_rates": "0.1, 0.01", "hidden_sizes": "0, 8", "epochs": 30}})
            res = job["result_data"]
            assert res["models_trained"] == 4 and res["rejected"] == 0
            assert res["best_validation"]["accuracy"] > 0.85
            assert {o["filename"] for o in outputs} >= {"best-model.npz", "sweep-report.json"}

            # ---- distributed training: 2 machines x 3 rounds
            job, outputs = await run_job({"workload_type": "ml_distributed", "asset_id": data, "input_params": {
                "workers": 2, "rounds": 3, "local_steps": 40, "hidden": 8, "inner_lr": 0.1}})
            assert job["total_tasks"] == 6 and len(job["result_data"]["history"]) == 3
            assert job["result_data"]["final_validation"]["accuracy"] > 0.85
            assert any(o["filename"] == "model.npz" for o in outputs)

            # ---- video: 3 encode segments + 1 merge
            if native_ffmpeg() is not None:
                run_tool("ffmpeg", ["-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-f", "lavfi",
                                    "-i", "testsrc=size=320x240:rate=24", "-f", "lavfi", "-i", "sine=frequency=330",
                                    "-t", "25", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "clip.mp4"],
                         tmp_path, timeout=120)
                video = await upload("clip.mp4", (tmp_path / "clip.mp4").read_bytes())
                job, outputs = await run_job({"workload_type": "video_transcode", "asset_id": video, "input_params": {
                    "duration_seconds": 25.0, "segment_seconds": 10, "resolution": "source", "codec": "h264"}}, timeout=120)
                assert job["total_tasks"] == 4
                assert {t["phase"] for t in job["tasks"]} == {"encode", "merge"}
                assert abs(job["result_data"]["duration_seconds"] - 25.0) < 1.0
                assert any(o["filename"] == "clip-h264-source.mp4" for o in outputs)

            # ---- reputation grew with verified work
            rep = (await c.get(f"/api/v1/machines/{mb['id']}", headers=B)).json()
            assert rep["verified_tasks"] > 0 and rep["reputation"] == 100

            # ---- rentals: Asha rents Bilal's machine, then ends early
            r = await c.post("/api/v1/rentals", headers=A, json={"machine_id": mb["id"], "hours": 2})
            assert r.status_code == 201, r.text
            rental = r.json()
            assert rental["reserved"] == 120
            listed = (await c.get("/api/v1/marketplace/machines", headers=C)).json()
            assert all(m["id"] != mb["id"] for m in listed)  # hidden from others while rented
            ended = (await c.post(f"/api/v1/rentals/{rental['id']}/end", headers=A)).json()
            assert ended["status"] == "ended_early" and 0 <= ended["charged"] <= 2

            # ---- circles: a circle-only machine is invisible to non-members
            circle = (await c.post("/api/v1/circles", headers=C, json={"name": "Study group"})).json()
            r = await c.put(f"/api/v1/machines/{mc['id']}/listing", headers=C, json={
                "rate_multiplier": 1.0, "visibility": "circle", "circle_id": circle["id"]})
            assert r.status_code == 200, r.text
            assert all(m["id"] != mc["id"] for m in (await c.get("/api/v1/marketplace/machines", headers=A)).json())
            joined = await c.post("/api/v1/circles/join", headers=A, json={"invite_code": circle["invite_code"]})
            assert joined.status_code == 200, joined.text
            assert any(m["id"] == mc["id"] for m in (await c.get("/api/v1/marketplace/machines", headers=A)).json())
    finally:
        for w, t in workers:
            w.stop()
            t.cancel()
        await asyncio.gather(*(t for _, t in workers), return_exceptions=True)
        cfg.storage_dir, cfg.platform_tasks_enabled, scheduler.platform_tasks_enabled = saved
        server.should_exit = True
        thread.join(timeout=5)


async def _connected(c, headers, machine_id):
    m = (await c.get(f"/api/v1/machines/{machine_id}", headers=headers)).json()
    return m if m["connected"] else None


async def _job_done(c, headers, job_id):
    j = (await c.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()
    return j if j["status"] in ("completed", "failed", "cancelled") else None
