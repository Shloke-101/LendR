"""Authenticated HTTP registration and outbound WebSocket worker transport."""

import asyncio
import json
from typing import Any, Callable, Optional

import httpx
import websockets

from executor import execute_task
from hardware import check_resource_limits, collect_hardware_snapshot


class WorkerCommunicationClient:
    """Manages worker registration, outbound WS loop, heartbeats, and auto-reconnect."""

    def __init__(
        self,
        *,
        api_url: str,
        ws_url: str,
        worker_name: str,
        max_cpu_percent: int = 80,
        max_ram_percent: int = 90,
        heartbeat_interval: int = 5,
        limits_from_cli: bool = False,
    ) -> None:
        self.api_url = api_url.rstrip("/")
        self.ws_url = ws_url.rstrip("/")
        self.worker_name = worker_name
        self.max_cpu_percent = max_cpu_percent
        self.max_ram_percent = max_ram_percent
        self.heartbeat_interval = heartbeat_interval
        # When limits were passed explicitly on the command line they win over the
        # dashboard Settings pushed by the coordinator.
        self.limits_from_cli = limits_from_cli
        self.battery_restrictions = True
        self.is_lending = True

        self.node_id: Optional[str] = None
        self.node_token: Optional[str] = None
        self.current_workload: Optional[str] = None
        self._stop_event = asyncio.Event()

    async def login_and_register(self, email: str, password: str, auto_register: bool = True) -> tuple[str, str]:
        """Authenticate user credentials and register this worker node."""
        async with httpx.AsyncClient(base_url=self.api_url, timeout=15.0) as client:
            login_resp = await client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": password},
            )
            if login_resp.status_code == 401 and auto_register:
                reg_user = await client.post(
                    "/api/v1/auth/register",
                    json={"email": email, "password": password},
                )
                reg_user.raise_for_status()
                access_token = reg_user.json()["access_token"]
            else:
                login_resp.raise_for_status()
                access_token = login_resp.json()["access_token"]

            snapshot = collect_hardware_snapshot(self.worker_name)
            reg_node = await client.post(
                "/api/v1/nodes/register",
                json=snapshot.to_register_payload(),
                headers={"Authorization": f"Bearer {access_token}"},
            )
            reg_node.raise_for_status()
            payload = reg_node.json()
            self.node_id = payload["node"]["id"]
            self.node_token = payload["node_token"]
            return self.node_id, self.node_token

    async def disconnect(self) -> None:
        """Notify coordinator of graceful shutdown."""
        if not self.node_id or not self.node_token:
            return
        try:
            async with httpx.AsyncClient(base_url=self.api_url, timeout=5.0) as client:
                await client.post(
                    "/api/v1/nodes/disconnect",
                    json={"node_id": self.node_id},
                    headers={"X-Node-Token": self.node_token},
                )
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
        """Connect outbound WebSocket, send heartbeats, execute tasks, and reconnect on failure."""
        if not self.node_id or not self.node_token:
            raise RuntimeError("Worker must register before connecting WebSocket.")

        backoff = 1.0
        attempts = 0

        while not self._stop_event.is_set():
            ws_endpoint = (
                f"{self.ws_url}/ws/worker?node_id={self.node_id}&node_token={self.node_token}"
            )
            try:
                async with websockets.connect(ws_endpoint) as ws:
                    backoff = 1.0
                    attempts = 0
                    if on_event:
                        on_event(f"Connected outbound WebSocket as node {self.node_id}")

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
            except Exception as exc:
                attempts += 1
                if on_event:
                    on_event(f"WebSocket connection lost ({exc}); reconnecting in {backoff:.1f}s")
                if max_reconnect_attempts is not None and attempts >= max_reconnect_attempts:
                    raise
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
                except asyncio.TimeoutError:
                    pass
                backoff = min(30.0, backoff * 2.0)

    async def _heartbeat_loop(self, ws: Any) -> None:
        while not self._stop_event.is_set():
            # psutil sampling blocks briefly; keep it off the event loop.
            snap = await asyncio.to_thread(collect_hardware_snapshot, self.worker_name)
            await ws.send(
                json.dumps(snap.to_heartbeat_payload(self.node_id, self.current_workload))
            )
            await asyncio.sleep(self.heartbeat_interval)

    async def _receive_loop(
        self, ws: Any, *, on_event: Optional[Callable[[str], None]] = None
    ) -> None:
        async for raw in ws:
            if self._stop_event.is_set():
                break
            msg = json.loads(raw)
            msg_type = msg.get("type")

            if msg_type == "config":
                self._apply_config(msg, on_event)
                continue

            if msg_type == "task_assign":
                task_id = msg["task_id"]
                workload_type = msg["workload_type"]
                input_data = msg["input_data"]

                ok, reason = await asyncio.to_thread(
                    check_resource_limits,
                    self.max_cpu_percent,
                    self.max_ram_percent,
                    battery_restrictions=self.battery_restrictions,
                )
                if not ok:
                    # Declining is not a task failure: the coordinator requeues it
                    # for another node without consuming a retry.
                    if on_event:
                        on_event(f"Declined task {task_id}: {reason}")
                    await ws.send(
                        json.dumps({"type": "task_reject", "task_id": task_id, "reason": reason})
                    )
                    continue

                self.current_workload = workload_type
                if on_event:
                    on_event(f"Executing {workload_type} task {task_id}")
                try:
                    output = await asyncio.to_thread(execute_task, workload_type, input_data)
                    await ws.send(
                        json.dumps(
                            {
                                "type": "task_result",
                                "task_id": task_id,
                                "output_data": output,
                            }
                        )
                    )
                    if on_event:
                        on_event(
                            f"Completed task {task_id} in {output.get('duration_ms', 0)} ms"
                        )
                except Exception as exc:
                    await ws.send(
                        json.dumps(
                            {
                                "type": "task_error",
                                "task_id": task_id,
                                "error": str(exc),
                            }
                        )
                    )
                finally:
                    self.current_workload = None

    def _apply_config(self, msg: dict, on_event: Optional[Callable[[str], None]]) -> None:
        """Apply lending state and owner limits pushed by the coordinator."""
        self.is_lending = bool(msg.get("is_lending", True))
        if not self.limits_from_cli:
            if msg.get("max_cpu_percent") is not None:
                self.max_cpu_percent = int(msg["max_cpu_percent"])
            if msg.get("max_ram_percent") is not None:
                self.max_ram_percent = int(msg["max_ram_percent"])
            self.battery_restrictions = bool(msg.get("battery_restrictions", True))
        if on_event:
            src = "command line" if self.limits_from_cli else "dashboard settings"
            on_event(
                f"Lending {'ON' if self.is_lending else 'PAUSED'} | limits from {src}: "
                f"CPU <= {self.max_cpu_percent}%, RAM <= {self.max_ram_percent}%"
            )

