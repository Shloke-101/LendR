"""Worker agent runner."""

import asyncio
import signal
from typing import Optional

from communication import AuthError, WorkerCommunicationClient
from config import WorkerSettings
from hardware import collect_hardware_snapshot


def log(msg: str) -> None:
    print(f"[LendR] {msg}", flush=True)


async def run_worker_agent(
    *,
    connect_key: str,
    api_url: Optional[str] = None,
    ws_url: Optional[str] = None,
    max_cpu_percent: Optional[int] = None,
    max_ram_percent: Optional[int] = None,
) -> int:
    cfg = WorkerSettings()
    resolved_api = api_url or cfg.api_url
    client = WorkerCommunicationClient(
        api_url=resolved_api,
        ws_url=ws_url or cfg.ws_url or None,
        connect_key=connect_key,
        max_cpu_percent=max_cpu_percent or cfg.max_cpu_percent,
        max_ram_percent=max_ram_percent or cfg.max_ram_percent,
        limits_from_cli=max_cpu_percent is not None or max_ram_percent is not None,
    )

    snap = collect_hardware_snapshot()
    log(
        f"Detected {snap.cpu_model} ({snap.cpu_cores} threads), "
        f"{snap.total_ram / 1024**3:.1f} GB RAM, {snap.operating_system}"
    )

    # Retry the initial connect while the coordinator is starting up.
    delay = 2.0
    while True:
        try:
            await client.connect()
            break
        except AuthError as exc:
            log(f"Connect key rejected: {exc}")
            return 2
        except Exception as exc:
            log(f"Coordinator at {resolved_api} not reachable ({exc}); retrying in {delay:.0f}s")
            await asyncio.sleep(delay)
            delay = min(30.0, delay * 2)
    log(f"Authenticated as machine '{client.machine_name}' with {resolved_api}")

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, client.stop)
        except NotImplementedError:
            pass  # Windows

    try:
        await client.run_forever(on_event=log)
    except AuthError as exc:
        log(f"Connect key rejected: {exc}")
        return 2
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        client.stop()
        await client.disconnect()
        log("Disconnected. Machine is now offline.")
    return 0
