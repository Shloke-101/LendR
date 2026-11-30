"""Worker node registration, heartbeat, and status routes."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.node import Node
from app.models.user import User
from app.schemas.node import (
    NodeDisconnectRequest,
    NodeHeartbeatRequest,
    NodeLendingToggleRequest,
    NodeOut,
    NodeRegisterRequest,
    NodeRegisterResponse,
)
from app.scheduler.dispatcher import build_worker_config, idle_status, scheduler
from app.services.security import generate_node_token, get_current_user, verify_node_token
from app.services.ws_hub import hub

router = APIRouter(prefix="/api/v1/nodes", tags=["Nodes"])


async def _authorize_node(
    db: AsyncSession,
    node_id: str,
    node_token: str | None,
    user: User | None = None,
) -> Node:
    result = await db.execute(select(Node).where(Node.id == node_id))
    node = result.scalar_one_or_none()
    if node is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Node not found.")

    if node_token and verify_node_token(node_token, node.credential_hash):
        return node
    if user is not None and node.user_id == user.id:
        return node

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Valid node credential or owner token required.",
    )


@router.post("/register", response_model=NodeRegisterResponse, status_code=status.HTTP_201_CREATED)
async def register_node(
    payload: NodeRegisterRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Register or re-register a worker node and issue a fresh node credential."""
    raw_token, token_hash = generate_node_token()
    now = datetime.now(timezone.utc)

    existing_res = await db.execute(
        select(Node).where(
            Node.user_id == current_user.id,
            Node.device_name == payload.device_name,
        )
    )
    node = existing_res.scalar_one_or_none()

    if node is None:
        node = Node(
            user_id=current_user.id,
            device_name=payload.device_name,
            operating_system=payload.operating_system,
            cpu_model=payload.cpu_model,
            cpu_cores=payload.cpu_cores,
            total_ram=payload.total_ram,
            available_ram=payload.available_ram,
            cpu_usage=payload.cpu_usage,
            ram_usage=payload.ram_usage,
            gpu_info=payload.gpu_info,
            status="online",
            is_lending=True,
            credential_hash=token_hash,
            last_heartbeat=now,
        )
        db.add(node)
    else:
        node.operating_system = payload.operating_system
        node.cpu_model = payload.cpu_model
        node.cpu_cores = payload.cpu_cores
        node.total_ram = payload.total_ram
        node.available_ram = payload.available_ram
        node.cpu_usage = payload.cpu_usage
        node.ram_usage = payload.ram_usage
        node.gpu_info = payload.gpu_info
        # Lending preference survives re-registration.
        node.status = idle_status(node)
        node.credential_hash = token_hash
        node.last_heartbeat = now

    await db.commit()
    await db.refresh(node)
    await hub.broadcast_to_user(
        current_user.id, {"type": "node_updated", "node_id": node.id}
    )
    return NodeRegisterResponse(node=NodeOut.model_validate(node), node_token=raw_token)


@router.get("/me", response_model=list[NodeOut])
async def list_my_nodes(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return all nodes registered to the authenticated user."""
    result = await db.execute(
        select(Node).where(Node.user_id == current_user.id).order_by(Node.created_at.desc())
    )
    return list(result.scalars().all())


@router.post("/heartbeat", response_model=NodeOut)
async def node_heartbeat(
    payload: NodeHeartbeatRequest,
    x_node_token: str | None = Header(default=None, alias="X-Node-Token"),
    db: AsyncSession = Depends(get_db),
):
    """Update worker node live resource telemetry and heartbeat timestamp."""
    node = await _authorize_node(db, payload.node_id, x_node_token)
    node.available_ram = payload.available_ram
    node.cpu_usage = payload.cpu_usage
    node.ram_usage = payload.ram_usage
    node.current_workload = payload.current_workload
    if payload.status == "busy":
        node.status = "busy"
    elif payload.status in ("online", "paused"):
        node.status = idle_status(node)
    node.last_heartbeat = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(node)
    await hub.broadcast_to_user(node.user_id, {"type": "node_updated", "node_id": node.id})
    return node


@router.post("/disconnect", response_model=NodeOut)
async def disconnect_node(
    payload: NodeDisconnectRequest,
    x_node_token: str | None = Header(default=None, alias="X-Node-Token"),
    db: AsyncSession = Depends(get_db),
):
    """Gracefully mark a worker node offline."""
    node = await _authorize_node(db, payload.node_id, x_node_token)
    node.status = "offline"
    node.current_workload = None
    await db.commit()
    await db.refresh(node)
    await hub.unregister_worker(node.id)
    await hub.broadcast_to_user(node.user_id, {"type": "node_updated", "node_id": node.id})
    return node


@router.post("/{node_id}/lending", response_model=NodeOut)
async def toggle_node_lending(
    node_id: str,
    payload: NodeLendingToggleRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Allow dashboard owner to enable or pause lending on one of their nodes."""
    node = await _authorize_node(db, node_id, None, user=current_user)
    node.is_lending = payload.is_lending
    # A busy node finishes its current task first, then goes idle as paused/online.
    if node.status in ("online", "paused"):
        node.status = idle_status(node)
    await db.commit()
    await db.refresh(node)
    await hub.send_to_worker(node.id, await build_worker_config(db, node))
    await hub.broadcast_to_user(current_user.id, {"type": "node_updated", "node_id": node.id})
    if payload.is_lending:
        scheduler.trigger()
    return node


@router.get("", response_model=list[NodeOut])
async def list_network_nodes(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List online and registered nodes visible in the network."""
    _ = current_user
    result = await db.execute(select(Node).order_by(Node.last_heartbeat.desc().nullslast()))
    return list(result.scalars().all())

