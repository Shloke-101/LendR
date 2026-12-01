"""Worker transport: HTTP connect + authenticated outbound WebSocket with heartbeats."""

import asyncio
import json
from typing import Any, Callable, Optional

import httpx
import websockets

from executor import execute_task
from hardware import check_resource_limits, collect_hardware_snapshot

WORKER_VERSION = "1.0.0"


class AuthError(Exception):
    """The coordinator rejected the connect key. Retrying will not help."""


class WorkerCommunicationClient:
    """Connects a machine to LendR, keeps it alive with heartbeats, runs assigned tasks."""

    def __init__(
        self,
        *,
        api_url: str,
        connect_key: str,
        ws_url: Optional[str] = None,
        max_cpu_percent: int = 90,
        max_ram_percent: int = 90,
        heartbeat_interval: int = 5,
        limits_from_cli: bool = False,
    ) -> None:
        self.api_url = api_url.rstrip("/")
        self.ws_url = (ws_url or self.api_url.replace("http", "ws", 1)).rstrip("/")
        self.connect_key = connect_key.strip()
        self.max_cpu_percent = max_cpu_percent
        self.max_ram_percent = max_ram_percent
        self.heartbeat_interval = heartbeat_interval
        # Limits passed on the command line win over dashboard settings.
        self.limits_from_cli = limits_from_cli
        self.battery_restrictions = True
        self.is_sharing = False

        self.machine_id: Optional[str] = None
        self.machine_name: Optional[str] = None
        self.current_workload: Optional[str] = None
        self.tasks_completed = 0
        self._stop_event = asyncio.Event()

    @property
    def _headers(self) -> dict[str, str]:
        return {"X-Worker-Key": self.connect_key}

    async def connect(self) -> str:
        """Authenticate with the connect key and report this machine's hardware."""
        snapshot = await asyncio.to_thread(collect_hardware_snapshot)
        payload = snapshot.to_connect_payload()
        payload["worker_version"] = WORKER_VERSION
        async with httpx.AsyncClient(base_url=self.api_url, timeout=15.0) as client:
            resp = await client.post("/api/v1/workers/connect", json=payload, headers=self._headers)
        if resp.status_code == 401:
            raise AuthError(resp.json().get("detail", "Invalid connect key."))
        resp.raise_for_status()
        data = resp.json()
        self.machine_id = data["machine_id"]
        self.machine_name = data["name"]
        self.is_sharing = bool(data["is_sharing"])
        self.heartbeat_interval = int(data.get("heartbeat_interval_seconds", self.heartbeat_interval))
        return self.machine_id

    async def disconnect(self) -> None:
        """Tell the coordinator we are going away so the machine shows offline at once."""
        try:
            async with httpx.AsyncClient(base_url=self.api_url, timeout=5.0) as client:
                await client.post("/api/v1/workers/disconnect", headers=self._headers)
        except Exception:
            pass

    def stop(self) -> None:
        self._stop_event.set()

    async def run_forever(
        self,
        *,
        on_event: Optional[Callable[[str], None]] = None,
        max_reconnect_attempts: Optional[int] = None,
    ) -> None:
        """Keep an outbound WebSocket open, reconnecting with backoff on failure."""
        backoff = 1.0
        attempts = 0
        while not self._stop_event.is_set():
            try:
                async with websockets.connect(f"{self.ws_url}/ws/worker") as ws:
                    await ws.send(json.dumps({"type": "auth", "key": self.connect_key}))
                    reply = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
                    if reply.get("type") == "auth_error":
                        raise AuthError(reply.get("detail", "Invalid connect key."))
                    backoff = 1.0
                    attempts = 0
                    if on_event:
                        on_event(f"Online as '{self.machine_name}' ({self.machine_id})")
                    hb_task = asyncio.create_task(self._heartbeat_loop(ws))
                    try:
                        await self._receive_loop(ws, on_event=on_event)
                    finally:
                        hb_task.cancel()
                        try:
                            await hb_task
                        except asyncio.CancelledError:
                            pass
            except asyncio.CancelledError:
                break
            except AuthError:
                raise
            except Exception as exc:
                attempts += 1
                if on_event:
                    on_event(f"Connection lost ({exc}); reconnecting in {backoff:.0f}s")
                if max_reconnect_attempts is not None and attempts >= max_reconnect_attempts:
                    raise
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
                except asyncio.TimeoutError:
                    pass
                backoff = min(30.0, backoff * 2.0)

    async def _heartbeat_loop(self, ws: Any) -> None:
        while not self._stop_event.is_set():
            snap = await asyncio.to_thread(collect_hardware_snapshot)
            await ws.send(json.dumps(snap.to_heartbeat_payload(self.current_workload)))
            await asyncio.sleep(self.heartbeat_interval)

    async def _receive_loop(self, ws: Any, *, on_event: Optional[Callable[[str], None]] = None) -> None:
        async for raw in ws:
            if self._stop_event.is_set():
                break
            msg = json.loads(raw)
            msg_type = msg.get("type")
            if msg_type == "config":
                self._apply_config(msg, on_event)
            elif msg_type == "task_assign":
                await self._run_task(ws, msg, on_event)

    async def _run_task(self, ws: Any, msg: dict, on_event: Optional[Callable[[str], None]]) -> None:
        task_id = msg["task_id"]
        workload_type = msg["workload_type"]
        ok, reason = await asyncio.to_thread(
            check_resource_limits,
            self.max_cpu_percent,
            self.max_ram_percent,
            battery_restrictions=self.battery_restrictions,
        )
        if not ok:
            # Declining is not a failure: the coordinator gives the task to another machine.
            if on_event:
                on_event(f"Declined task: {reason}")
            await ws.send(json.dumps({"type": "task_reject", "task_id": task_id, "reason": reason}))
            return

        self.current_workload = workload_type
        await ws.send(json.dumps({"type": "task_started", "task_id": task_id}))
        if on_event:
            on_event(f"Running {workload_type} task {task_id[:8]}")
        try:
            output = await asyncio.to_thread(execute_task, workload_type, msg["input_data"])
            await ws.send(json.dumps({"type": "task_result", "task_id": task_id, "output_data": output}))
            self.tasks_completed += 1
            if on_event:
                on_event(f"Finished task {task_id[:8]} in {output.get('duration_ms', 0)} ms")
        except Exception as exc:
            await ws.send(json.dumps({"type": "task_error", "task_id": task_id, "error": str(exc)}))
            if on_event:
                on_event(f"Task {task_id[:8]} failed: {exc}")
        finally:
            self.current_workload = None

    def _apply_config(self, msg: dict, on_event: Optional[Callable[[str], None]]) -> None:
        self.is_sharing = bool(msg.get("is_lending", False))
        if not self.limits_from_cli:
            if msg.get("max_cpu_percent") is not None:
                self.max_cpu_percent = int(msg["max_cpu_percent"])
            if msg.get("max_ram_percent") is not None:
                self.max_ram_percent = int(msg["max_ram_percent"])
            self.battery_restrictions = bool(msg.get("battery_restrictions", True))
        if on_event:
            state = "SHARING" if self.is_sharing else "NOT SHARING (start sharing from My Machines)"
            on_event(
                f"{state} | limits: CPU <= {self.max_cpu_percent}%, RAM <= {self.max_ram_percent}%"
            )
