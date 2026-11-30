"""Worker agent orchestration runner."""

import asyncio
import signal
from typing import Optional

from communication import WorkerCommunicationClient
from config import WorkerSettings
from hardware import collect_hardware_snapshot


async def run_worker_agent(
    *,
    email: str,
    password: str,
    worker_name: Optional[str] = None,
    api_url: Optional[str] = None,
    ws_url: Optional[str] = None,
    max_cpu_percent: Optional[int] = None,
    max_ram_percent: Optional[int] = None,
    heartbeat_interval: Optional[int] = None,
) -> None:
    """Initialize hardware, register node, and run outbound WebSocket loop."""
    cfg = WorkerSettings()
    resolved_name = worker_name or cfg.worker_name
    resolved_api = api_url or cfg.api_url
    resolved_ws = ws_url or cfg.ws_url
    resolved_cpu = max_cpu_percent or cfg.max_cpu_percent
    resolved_ram = max_ram_percent or cfg.max_ram_percent
    limits_from_cli = max_cpu_percent is not None or max_ram_percent is not None
    resolved_hb = heartbeat_interval or cfg.heartbeat_interval_seconds

    snap = collect_hardware_snapshot(resolved_name)
    print(
        f"[LendR Worker] Hardware detected: {snap.device_name} | {snap.operating_system} | "
        f"{snap.cpu_model} ({snap.cpu_cores} cores) | "
        f"RAM {snap.available_ram // (1024**2)}/{snap.total_ram // (1024**2)} MB"
    )

    client = WorkerCommunicationClient(
        api_url=resolved_api,
        ws_url=resolved_ws,
        worker_name=resolved_name,
        max_cpu_percent=resolved_cpu,
        max_ram_percent=resolved_ram,
        heartbeat_interval=resolved_hb,
        limits_from_cli=limits_from_cli,
    )

    node_id, _ = await client.login_and_register(email=email, password=password)
    print(f"[LendR Worker] Registered node_id={node_id} with {resolved_api}")

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, client.stop)
        except NotImplementedError:
            # Windows event loop does not implement add_signal_handler
            pass

    try:
        await client.run_forever(on_event=lambda msg: print(f"[LendR Worker] {msg}"))
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        client.stop()
        await client.disconnect()
        print(f"[LendR Worker] Disconnected node_id={node_id}")

