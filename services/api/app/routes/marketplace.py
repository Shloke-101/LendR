"""Compute Marketplace: machines other users are sharing right now."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.node import Node
from app.models.user import User
from app.schemas.job import WorkloadOut
from app.schemas.machine import MarketplaceMachineDetail, MarketplaceMachineOut
from app.services.security import get_current_user
from app.services.views import is_listed, machine_stats, marketplace_out
from app.services.workloads import get_marketplace_catalog
from app.services.ws_hub import hub

router = APIRouter(prefix="/api/v1/marketplace", tags=["Marketplace"])

GB = 1024**3


@router.get("/machines", response_model=list[MarketplaceMachineOut])
async def list_marketplace_machines(
    min_cores: int = Query(0, ge=0, le=1024),
    min_ram_gb: float = Query(0, ge=0, le=4096),
    gpu: bool = Query(False, description="Only machines that report a GPU"),
    available_only: bool = Query(False, description="Hide machines busy with a task"),
    include_own: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Machines that are connected AND sharing. Offline machines are never listed.
    Owner identity and machine names are never exposed (anonymised id only)."""
    connected = await hub.get_connected_worker_ids()
    if not connected:
        return []
    stmt = select(Node).where(
        Node.id.in_(connected), Node.is_lending.is_(True), Node.status.in_(["online", "busy"])
    )
    if not include_own:
        stmt = stmt.where(Node.user_id != current_user.id)
    nodes = [n for n in (await db.execute(stmt)).scalars().all() if is_listed(n)]
    stats = await machine_stats(db, [n.id for n in nodes])
    out = [marketplace_out(n, stats[n.id][0], current_user.id) for n in nodes]
    out = [
        m
        for m in out
        if m.cpu_cores >= min_cores
        and m.available_ram >= min_ram_gb * GB
        and (m.gpu_available or not gpu)
        and (m.available_now or not available_only)
    ]
    out.sort(key=lambda m: (not m.available_now, -m.cpu_cores, -m.available_ram))
    return out


@router.get("/machines/{machine_id}", response_model=MarketplaceMachineDetail)
async def get_marketplace_machine(
    machine_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    node = (await db.execute(select(Node).where(Node.id == machine_id))).scalar_one_or_none()
    if node is None or node.first_connected_at is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Machine not found.")
    stats = await machine_stats(db, [node.id])
    base = marketplace_out(node, stats[node.id][0], current_user.id)
    return MarketplaceMachineDetail(
        **base.model_dump(), listed=is_listed(node), member_since=node.created_at
    )


@router.get("/workloads", response_model=list[WorkloadOut])
async def list_workloads(current_user: User = Depends(get_current_user)):
    """The predefined, allowlisted job types a borrower can run, with real prices."""
    _ = current_user
    return get_marketplace_catalog()
