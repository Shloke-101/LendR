"""Worker agent endpoints, authenticated with a machine connect key.

Flow: POST /api/v1/workers/connect (report hardware) -> WebSocket /ws/worker
(first message authenticates; then heartbeats, task assignment and results).
Connecting over HTTP does not make a machine online; only the live WebSocket does.
"""

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.notification import Notification
from app.schemas.machine import WorkerConnectRequest, WorkerConnectResponse
from app.services.pricing import node_tier, clamp_listing
from app.services.security import authenticate_worker_key
from app.services.ws_hub import hub

router = APIRouter(prefix="/api/v1/workers", tags=["Workers"])

HEARTBEAT_INTERVAL_SECONDS = 5


async def _require_worker(db: AsyncSession, key: str | None):
    node = await authenticate_worker_key(db, key)
    if node is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Invalid connect key. Copy the key from My Machines, or generate a new one.",
        )
    return node


@router.post("/connect", response_model=WorkerConnectResponse)
async def worker_connect(
    payload: WorkerConnectRequest,
    x_worker_key: str | None = Header(default=None, alias="X-Worker-Key"),
    db: AsyncSession = Depends(get_db),
):
    """Authenticate the worker and record the machine's real hardware."""
    node = await _require_worker(db, x_worker_key)
    node.operating_system = payload.operating_system
    node.cpu_model = payload.cpu_model
    node.cpu_cores = payload.cpu_cores
    node.total_ram = payload.total_ram
    node.available_ram = payload.available_ram
    node.cpu_usage = payload.cpu_usage
    node.ram_usage = payload.ram_usage
    node.gpu_info = payload.gpu_info
    node.worker_version = payload.worker_version
    # Older workers report no capabilities: they can run the built-in Python workloads.
    node.capabilities = payload.capabilities or ["python"]
    # The hardware may have changed: keep the listing within the machine's tier caps.
    if clamp_listing(node):
        tier = node_tier(node)
        db.add(
            Notification(
                user_id=node.user_id,
                kind="listing_lowered",
                title="Listing price lowered",
                body=(
                    f"{node.device_name} is rated {tier.label}, so its price was lowered to at most "
                    f"{tier.max_rate_multiplier:g}x the market rate and {tier.max_hourly_rate:,} credits/h."
                ),
                link=f"/machines/{node.id}",
            )
        )
    await db.commit()
    await hub.broadcast_to_user(node.user_id, {"type": "machine_updated"})
    return WorkerConnectResponse(
        machine_id=node.id,
        name=node.device_name,
        is_sharing=node.is_lending,
        heartbeat_interval_seconds=HEARTBEAT_INTERVAL_SECONDS,
        websocket_path="/ws/worker",
    )


@router.post("/disconnect", status_code=status.HTTP_204_NO_CONTENT)
async def worker_disconnect(
    x_worker_key: str | None = Header(default=None, alias="X-Worker-Key"),
    db: AsyncSession = Depends(get_db),
):
    """Graceful shutdown: close the live connection so the machine shows offline."""
    node = await _require_worker(db, x_worker_key)
    node.status = "offline"
    node.current_workload = None
    await db.commit()
    await hub.disconnect_worker(node.id)
    await hub.broadcast_to_user(node.user_id, {"type": "machine_updated"})
    await hub.broadcast_all_ui({"type": "network_updated"})
