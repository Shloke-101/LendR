"""Compute Marketplace: the service catalogue and the machines being shared right now."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.circle import Circle
from app.models.node import Node
from app.models.user import User
from app.scheduler.dispatcher import load_context
from app.schemas.job import WorkloadOut
from app.schemas.machine import MarketplaceMachineDetail, MarketplaceMachineOut
from app.services.security import get_current_user
from app.services.views import is_listed, machine_stats, marketplace_out
from app.services.ws_hub import hub
from app.workloads import REGISTRY, task_price

router = APIRouter(prefix="/api/v1/marketplace", tags=["Marketplace"])

GB = 1024**3


async def _visible_nodes(db: AsyncSession, viewer: User, include_own: bool) -> tuple[list[Node], dict, dict[str, str]]:
    connected = await hub.get_connected_worker_ids()
    if not connected:
        return [], {}, {}
    stmt = select(Node).where(
        Node.id.in_(connected), Node.is_lending.is_(True), Node.status.in_(["online", "busy"])
    )
    if not include_own:
        stmt = stmt.where(Node.user_id != viewer.id)
    ctx = await load_context(db)
    nodes = []
    for n in (await db.execute(stmt)).scalars().all():
        if not is_listed(n):
            continue
        # Circle-only machines are visible to circle members (and their owner).
        if n.visibility == "circle" and n.user_id != viewer.id and not ctx.in_circle(n.circle_id, viewer.id):
            continue
        # A machine rented by someone else is hidden until the rental ends.
        renter = ctx.rentals.get(n.id)
        if renter is not None and renter != viewer.id and n.user_id != viewer.id:
            continue
        nodes.append(n)
    circle_ids = {n.circle_id for n in nodes if n.circle_id}
    names = {}
    if circle_ids:
        names = {c.id: c.name for c in (await db.execute(select(Circle).where(Circle.id.in_(circle_ids)))).scalars()}
    return nodes, ctx.rentals, names


@router.get("/machines", response_model=list[MarketplaceMachineOut])
async def list_marketplace_machines(
    min_cores: int = Query(0, ge=0, le=1024),
    min_ram_gb: float = Query(0, ge=0, le=4096),
    gpu: bool = Query(False, description="Only machines that report a GPU"),
    available_only: bool = Query(False, description="Hide machines busy with a task"),
    capability: Optional[str] = Query(None, max_length=20, description="e.g. ffmpeg, blender, numpy"),
    max_rate: Optional[float] = Query(None, ge=0.25, le=5.0),
    rentable: bool = Query(False, description="Only machines that can be rented by the hour"),
    sort: str = Query("recommended", pattern="^(recommended|price|power|reputation)$"),
    include_own: bool = Query(False),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Machines that are connected AND sharing. Offline machines are never listed.
    Owner identity and machine names are never exposed (anonymised id only)."""
    nodes, rentals, circle_names = await _visible_nodes(db, current_user, include_own)
    stats = await machine_stats(db, [n.id for n in nodes])
    out = [
        marketplace_out(n, stats[n.id][0], current_user.id, renter_id=rentals.get(n.id), circle_name=circle_names.get(n.circle_id or ""))
        for n in nodes
    ]
    out = [
        m
        for m in out
        if m.cpu_cores >= min_cores
        and m.available_ram >= min_ram_gb * GB
        and (m.gpu_available or not gpu)
        and (m.available_now or not available_only)
        and (capability is None or capability in m.capabilities or capability == "python")
        and (max_rate is None or m.rate_multiplier <= max_rate + 1e-9)
        and (m.rentable or not rentable)
    ]
    if sort == "price":
        out.sort(key=lambda m: (m.rate_multiplier, not m.available_now))
    elif sort == "power":
        out.sort(key=lambda m: (not m.gpu_available, -m.cpu_cores, -m.total_ram))
    elif sort == "reputation":
        out.sort(key=lambda m: (-m.reputation, -m.verified_tasks))
    else:
        out.sort(key=lambda m: (not m.available_now, -m.reputation, m.rate_multiplier, -m.cpu_cores))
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
    ctx = await load_context(db)
    if node.visibility == "circle" and node.user_id != current_user.id and not ctx.in_circle(node.circle_id, current_user.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Machine not found.")
    circle_name = None
    if node.circle_id:
        circle = (await db.execute(select(Circle).where(Circle.id == node.circle_id))).scalar_one_or_none()
        circle_name = circle.name if circle else None
    stats = await machine_stats(db, [node.id])
    base = marketplace_out(node, stats[node.id][0], current_user.id, renter_id=ctx.rentals.get(node.id), circle_name=circle_name)
    return MarketplaceMachineDetail(
        **base.model_dump(), listed=is_listed(node), member_since=node.created_at
    )


@router.get("/workloads", response_model=list[WorkloadOut])
async def list_workloads(
    include_benchmarks: bool = Query(True),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Every job type the marketplace offers, with its price per unit and how many
    machines that can run it are online right now."""
    nodes, rentals, _ = await _visible_nodes(db, current_user, include_own=False)
    free_nodes = [n for n in nodes if rentals.get(n.id) in (None, current_user.id)]
    out = []
    for w in REGISTRY.values():
        if not include_benchmarks and w.category == "Benchmarks & maths":
            continue
        need = set(w.requires) - {"python"}
        count = sum(
            1 for n in free_nodes
            if need <= set(n.capabilities or []) and (n.accepted_workloads is None or w.id in n.accepted_workloads)
        )
        manifest = w.manifest()
        defaults = {f["name"]: f.get("default") for f in manifest["fields"]}
        default_cost = 0
        if w.category == "Benchmarks & maths":
            default_cost = task_price(1, w.price_per_unit(), 1.0) * int(defaults.get("chunks") or 1)
        out.append(WorkloadOut(
            **manifest,
            machines_available=count,
            credits_per_task=task_price(1, w.price_per_unit(), 1.0),
            default_params=defaults,
            default_cost=default_cost,
        ))
    return out
