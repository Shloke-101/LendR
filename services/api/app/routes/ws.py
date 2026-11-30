"""Authenticated WebSocket endpoints for workers and frontend live updates."""

from datetime import datetime, timezone

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import select

import app.database as database
from app.models.node import Node
from app.scheduler.dispatcher import build_worker_config, idle_status, scheduler
from app.services.security import decode_access_token, verify_node_token
from app.services.ws_hub import hub

router = APIRouter(tags=["WebSockets"])


@router.websocket("/ws/worker")
async def worker_websocket(
    websocket: WebSocket,
    node_id: str = Query(...),
    node_token: str = Query(...),
):
    """Outbound authenticated WebSocket tunnel used by worker agents."""
    async with database.AsyncSessionLocal() as db:
        res = await db.execute(select(Node).where(Node.id == node_id))
        node = res.scalar_one_or_none()
        if node is None or not verify_node_token(node_token, node.credential_hash):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        user_id = node.user_id

    await websocket.accept()
    # Register the socket before marking the node online so the scheduler's stale
    # sweep never sees an "online" node without a live connection.
    await hub.register_worker(node_id, websocket)

    async with database.AsyncSessionLocal() as db:
        res = await db.execute(select(Node).where(Node.id == node_id))
        node = res.scalar_one()
        node.status = idle_status(node)
        node.current_workload = None
        node.last_heartbeat = datetime.now(timezone.utc)
        await db.commit()
        config_msg = await build_worker_config(db, node)

    await hub.send_to_worker(node_id, config_msg)
    await hub.broadcast_to_user(user_id, {"type": "node_updated", "node_id": node_id})
    scheduler.trigger()

    try:
        while True:
            message = await websocket.receive_json()
            msg_type = message.get("type")

            if msg_type == "heartbeat":
                async with database.AsyncSessionLocal() as db:
                    res = await db.execute(select(Node).where(Node.id == node_id))
                    node = res.scalar_one_or_none()
                    if node is not None:
                        node.available_ram = int(message.get("available_ram", node.available_ram))
                        node.cpu_usage = float(message.get("cpu_usage", node.cpu_usage))
                        node.ram_usage = float(message.get("ram_usage", node.ram_usage))
                        node.current_workload = message.get("current_workload")
                        node.last_heartbeat = datetime.now(timezone.utc)
                        if node.status == "offline":
                            node.status = idle_status(node)
                        await db.commit()
                await websocket.send_json({"type": "heartbeat_ack"})
                await hub.broadcast_to_user(
                    user_id, {"type": "node_updated", "node_id": node_id}
                )
                scheduler.trigger()

            elif msg_type == "task_result":
                task_id = str(message.get("task_id", ""))
                output_data = message.get("output_data") or {}
                await scheduler.handle_task_result(
                    database.AsyncSessionLocal, node_id, task_id, output_data
                )

            elif msg_type == "task_reject":
                task_id = str(message.get("task_id", ""))
                reason = str(message.get("reason", "Worker declined task"))
                await scheduler.handle_task_reject(
                    database.AsyncSessionLocal, node_id, task_id, reason
                )

            elif msg_type == "task_error":
                task_id = str(message.get("task_id", ""))
                error_msg = str(message.get("error", "Worker reported task failure"))
                await scheduler.handle_task_failure(
                    database.AsyncSessionLocal, node_id, task_id, error_msg
                )

    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        await hub.unregister_worker(node_id, websocket)
        if hub.is_worker_connected_sync(node_id):
            # A newer connection for this node replaced this one; leave its state alone.
            return
        async with database.AsyncSessionLocal() as db:
            res = await db.execute(select(Node).where(Node.id == node_id))
            node = res.scalar_one_or_none()
            if node is not None:
                node.status = "offline"
                node.current_workload = None
                await db.commit()
        await hub.broadcast_to_user(user_id, {"type": "node_updated", "node_id": node_id})
        scheduler.trigger()


@router.websocket("/ws/ui")
async def ui_websocket(
    websocket: WebSocket,
    token: str = Query(...),
):
    """Live updates WebSocket for authenticated dashboard sessions."""
    try:
        payload = decode_access_token(token)
        user_id = str(payload["sub"])
    except Exception:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await websocket.accept()
    await hub.register_ui(user_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        await hub.unregister_ui(user_id, websocket)
