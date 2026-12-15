"""WebSocket endpoints: worker agents and live dashboard updates."""

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select

import app.database as database
from app.models.node import Node
from app.models.notification import Notification
from app.scheduler.dispatcher import build_worker_config, idle_status, scheduler
from app.services.security import authenticate_worker_key, decode_access_token
from app.services.ws_hub import hub

router = APIRouter(tags=["WebSockets"])

AUTH_TIMEOUT_SECONDS = 10


async def _close_quietly(websocket: WebSocket) -> None:
    """Reject a connection; ignore errors if the client already went away."""
    try:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
    except Exception:
        pass


def _num(value, default, cast, lo=None, hi=None):
    try:
        v = cast(value)
    except (TypeError, ValueError):
        return default
    if lo is not None and v < lo:
        return default
    if hi is not None and v > hi:
        return default
    return v


@router.websocket("/ws/worker")
async def worker_websocket(websocket: WebSocket):
    """Worker tunnel. The first message must be {"type": "auth", "key": "<connect key>"}
    (the key is never put in the URL, so it does not end up in proxy logs)."""
    await websocket.accept()
    try:
        first = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT_SECONDS)
    except WebSocketDisconnect:
        return
    except Exception:
        await _close_quietly(websocket)
        return
    if not isinstance(first, dict) or first.get("type") != "auth":
        await _close_quietly(websocket)
        return

    async with database.AsyncSessionLocal() as db:
        node = await authenticate_worker_key(db, str(first.get("key", "")))
        if node is None:
            try:
                await websocket.send_json({"type": "auth_error", "detail": "Invalid connect key."})
            except Exception:
                pass
            await _close_quietly(websocket)
            return
        node_id, user_id = node.id, node.user_id

    # Register the socket before marking the node online so the stale sweep never
    # sees an online node without a live connection.
    await hub.register_worker(node_id, websocket)

    async with database.AsyncSessionLocal() as db:
        node = (await db.execute(select(Node).where(Node.id == node_id))).scalar_one()
        now = datetime.now(timezone.utc)
        if node.first_connected_at is None:
            node.first_connected_at = now
            db.add(
                Notification(
                    user_id=user_id,
                    kind="machine_connected",
                    title=f"{node.device_name} connected",
                    body="Your machine is online. Start sharing to earn credits.",
                    link=f"/machines/{node.id}",
                )
            )
        node.status = idle_status(node)
        node.current_workload = None
        node.last_heartbeat = now
        await db.commit()
        config_msg = await build_worker_config(db, node)

    await hub.send_to_worker(node_id, {"type": "auth_ok", "machine_id": node_id})
    await hub.send_to_worker(node_id, config_msg)
    await hub.broadcast_to_user(user_id, {"type": "machine_updated"})
    await hub.broadcast_all_ui({"type": "network_updated"})
    scheduler.trigger()

    try:
        while True:
            message = await websocket.receive_json()
            if not isinstance(message, dict):
                continue
            msg_type = message.get("type")

            if msg_type == "heartbeat":
                async with database.AsyncSessionLocal() as db:
                    node = (await db.execute(select(Node).where(Node.id == node_id))).scalar_one_or_none()
                    if node is None:
                        break
                    node.available_ram = _num(message.get("available_ram"), node.available_ram, int, 0)
                    node.cpu_usage = _num(message.get("cpu_usage"), node.cpu_usage, float, 0.0, 100.0)
                    node.ram_usage = _num(message.get("ram_usage"), node.ram_usage, float, 0.0, 100.0)
                    node.last_heartbeat = datetime.now(timezone.utc)
                    # Reconcile on every heartbeat: an idle node's status must match its
                    # sharing flag even if a concurrent update raced the connect handler.
                    if node.status in ("offline", "online", "paused"):
                        node.status = idle_status(node)
                    await db.commit()
                await websocket.send_json({"type": "heartbeat_ack"})
                await hub.broadcast_to_user(user_id, {"type": "machine_updated"})
                scheduler.trigger()

            elif msg_type == "task_started":
                await scheduler.handle_task_started(
                    database.AsyncSessionLocal, node_id, str(message.get("task_id", ""))
                )

            elif msg_type == "task_result":
                output = message.get("output_data")
                await scheduler.handle_task_result(
                    database.AsyncSessionLocal,
                    node_id,
                    str(message.get("task_id", "")),
                    output if isinstance(output, dict) else {},
                )

            elif msg_type == "task_reject":
                await scheduler.handle_task_reject(
                    database.AsyncSessionLocal,
                    node_id,
                    str(message.get("task_id", "")),
                    str(message.get("reason", "Machine declined the task"))[:500],
                )

            elif msg_type == "task_error":
                await scheduler.handle_task_failure(
                    database.AsyncSessionLocal,
                    node_id,
                    str(message.get("task_id", "")),
                    str(message.get("error", "Worker reported a failure"))[:2000],
                )

    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        await hub.unregister_worker(node_id, websocket)
        if not hub.is_worker_connected_sync(node_id):
            async with database.AsyncSessionLocal() as db:
                node = (await db.execute(select(Node).where(Node.id == node_id))).scalar_one_or_none()
                if node is not None:
                    node.status = "offline"
                    node.current_workload = None
                    await db.commit()
            await hub.broadcast_to_user(user_id, {"type": "machine_updated"})
            await hub.broadcast_all_ui({"type": "network_updated"})
            scheduler.trigger()


@router.websocket("/ws/ui")
async def ui_websocket(websocket: WebSocket):
    """Live update events for a signed-in dashboard.

    The first message must be {"type": "auth", "token": "<JWT>"}. The token is never
    put in the URL, so it cannot leak into server or proxy access logs."""
    await websocket.accept()
    try:
        first = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT_SECONDS)
        if not isinstance(first, dict) or first.get("type") != "auth":
            raise ValueError("expected auth message")
        user_id = str(decode_access_token(str(first.get("token", "")))["sub"])
    except WebSocketDisconnect:
        return  # client left before authenticating (e.g. page closed, server restart)
    except Exception:
        await _close_quietly(websocket)
        return
    await websocket.send_json({"type": "auth_ok"})
    await hub.register_ui(user_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await hub.unregister_ui(user_id, websocket)
