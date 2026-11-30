"""Task scheduler: dispatch, timeout/retry handling, verification, and LP settlement.

Credit model (LendR Points, LP):
- platform_earn / demo_borrow: free for the submitter; each verified task pays the
  provider node's owner ``lp_reward_per_task`` LP, funded by the platform.
- peer_borrow: the borrower's ``lp_cost`` is reserved at submission. On success it is
  settled (``spend``) and the exact same LP is paid out to the lenders whose nodes ran
  the tasks, split per task. Peer jobs never run on the borrower's own nodes. On
  failure/cancel the reservation is released and nobody is paid.
"""

import asyncio
import logging
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.job import Job
from app.models.node import Node
from app.models.task import Task
from app.models.user_settings import UserSettings
from app.services.points_service import record_transaction_idempotent
from app.services.workloads import split_lp_cost, verify_and_aggregate_job
from app.services.ws_hub import hub

logger = logging.getLogger("lendr.scheduler")

ACTIVE_TASK_STATES = ("assigned", "running")


def idle_status(node: Node) -> str:
    """Status a connected node should show when it has no running work."""
    return "online" if node.is_lending else "paused"


async def build_worker_config(db: AsyncSession, node: Node) -> dict[str, Any]:
    """Build the config message pushed to a worker (lending state + owner's limits)."""
    res = await db.execute(select(UserSettings).where(UserSettings.user_id == node.user_id))
    us = res.scalar_one_or_none()
    return {
        "type": "config",
        "is_lending": node.is_lending,
        "max_cpu_percent": us.max_cpu_percent if us else None,
        "max_ram_percent": us.max_ram_percent if us else None,
        "battery_restrictions": us.battery_restrictions if us else True,
    }


class TaskScheduler:
    """Coordinates distributed task assignment, timeouts, retries, and result verification."""

    def __init__(
        self,
        *,
        task_timeout_seconds: int | None = None,
        node_stale_seconds: int | None = None,
        max_retries: int | None = None,
        max_concurrent_per_node: int | None = None,
        reject_cooldown_seconds: int | None = None,
    ) -> None:
        cfg = get_settings()
        self.task_timeout_seconds = task_timeout_seconds or cfg.task_timeout_seconds
        self.node_stale_seconds = node_stale_seconds or cfg.node_stale_seconds
        self.max_retries = max_retries if max_retries is not None else cfg.max_task_retries
        self.max_concurrent_per_node = (
            max_concurrent_per_node or cfg.max_concurrent_tasks_per_node
        )
        self.reject_cooldown_seconds = (
            reject_cooldown_seconds or cfg.node_reject_cooldown_seconds
        )
        self._wakeup = asyncio.Event()
        self._stop_event = asyncio.Event()
        self._runner_task: asyncio.Task | None = None
        self._dispatch_lock = asyncio.Lock()
        # node_id -> monotonic time until which the node gets no new tasks
        self._node_cooldown_until: dict[str, float] = {}
        # Results for the same job are processed one at a time so the "last chunk
        # finished -> verify & settle" step can never be missed or run twice.
        self._job_locks: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    # ------------------------------------------------------------------ lifecycle
    def start(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        """Start background scheduling and timeout watchdog loop."""
        if self._runner_task is not None and not self._runner_task.done():
            return
        self._wakeup = asyncio.Event()
        self._stop_event = asyncio.Event()
        self._dispatch_lock = asyncio.Lock()
        self._node_cooldown_until.clear()
        self._job_locks = defaultdict(asyncio.Lock)
        self._runner_task = asyncio.create_task(self._loop(session_factory))

    async def stop(self) -> None:
        """Stop background scheduler cleanly."""
        self._stop_event.set()
        self._wakeup.set()
        if self._runner_task is not None:
            try:
                await asyncio.wait_for(self._runner_task, timeout=3.0)
            except (asyncio.TimeoutError, RuntimeError):
                self._runner_task.cancel()
            self._runner_task = None

    def trigger(self) -> None:
        """Wake scheduler immediately when new tasks or workers arrive."""
        self._wakeup.set()

    async def _loop(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        while not self._stop_event.is_set():
            try:
                await self.tick(session_factory)
            except Exception:
                logger.exception("Scheduler tick failed")
            self._wakeup.clear()
            try:
                await asyncio.wait_for(self._wakeup.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                continue

    async def tick(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        """Run one pass of stale-node checks, timeout retries, and task dispatching."""
        async with self._dispatch_lock:
            await self.check_timeouts_and_stale_nodes(session_factory)
            await self.dispatch_pending_tasks(session_factory)

    def _in_cooldown(self, node_id: str) -> bool:
        until = self._node_cooldown_until.get(node_id)
        if until is None:
            return False
        if time.monotonic() >= until:
            self._node_cooldown_until.pop(node_id, None)
            return False
        return True

    # ------------------------------------------------------------------ watchdog
    async def check_timeouts_and_stale_nodes(
        self, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        now = datetime.now(timezone.utc)
        stale_cutoff = now - timedelta(seconds=self.node_stale_seconds)
        timeout_cutoff = now - timedelta(seconds=self.task_timeout_seconds)
        connected_ids = set(await hub.get_connected_worker_ids())

        async with session_factory() as db:
            nodes_res = await db.execute(
                select(Node).where(Node.status.in_(["online", "busy", "paused"]))
            )
            stale_node_ids: list[str] = []
            for node in nodes_res.scalars().all():
                last_hb = node.last_heartbeat
                if last_hb is not None and last_hb.tzinfo is None:
                    last_hb = last_hb.replace(tzinfo=timezone.utc)
                # A node is stale if it stopped heart-beating, or the coordinator
                # restarted and the node has no live socket here.
                if last_hb is None or last_hb < stale_cutoff or node.id not in connected_ids:
                    node.status = "offline"
                    node.current_workload = None
                    stale_node_ids.append(node.id)
                    await hub.unregister_worker(node.id)
                    await hub.broadcast_to_user(
                        node.user_id, {"type": "node_updated", "node_id": node.id}
                    )

            tasks_res = await db.execute(
                select(Task)
                .options(selectinload(Task.job))
                .where(Task.status.in_(ACTIVE_TASK_STATES))
            )
            for task in tasks_res.scalars().all():
                assigned_at = task.assigned_at
                if assigned_at is not None and assigned_at.tzinfo is None:
                    assigned_at = assigned_at.replace(tzinfo=timezone.utc)
                is_orphaned = (
                    task.assigned_node_id in stale_node_ids
                    or task.assigned_node_id not in connected_ids
                )
                is_timed_out = assigned_at is not None and assigned_at < timeout_cutoff
                if is_orphaned:
                    # Worker vanished: not the task's fault, requeue without a retry.
                    self._requeue(task, "Assigned worker went offline; requeued.")
                elif is_timed_out:
                    await self._apply_task_failure(
                        db, task, f"Task exceeded {self.task_timeout_seconds}s timeout."
                    )

            await db.commit()

        await self._finalize_stranded_jobs(session_factory)

    async def _finalize_stranded_jobs(
        self, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        """Self-heal: finalize running jobs whose tasks are all completed."""
        async with session_factory() as db:
            res = await db.execute(select(Job.id).where(Job.status == "running"))
            job_ids = [row[0] for row in res.all()]
        for job_id in job_ids:
            async with self._job_locks[job_id]:
                users: set[str] = set()
                async with session_factory() as db:
                    job = await self._lock_job(db, job_id)
                    if job is None or job.status != "running":
                        continue
                    users = await self._maybe_finalize_job(db, job)
                    await db.commit()
                if users:
                    await self._notify(users, job_id)

    # ------------------------------------------------------------------ dispatch
    async def dispatch_pending_tasks(
        self, session_factory: async_sessionmaker[AsyncSession]
    ) -> None:
        connected_ids = set(await hub.get_connected_worker_ids())
        if not connected_ids:
            return

        async with session_factory() as db:
            nodes_res = await db.execute(
                select(Node).where(
                    Node.id.in_(connected_ids),
                    Node.status.in_(["online", "busy"]),
                    Node.is_lending.is_(True),
                )
            )
            eligible_nodes = [
                n for n in nodes_res.scalars().all() if not self._in_cooldown(n.id)
            ]
            if not eligible_nodes:
                return

            active_res = await db.execute(
                select(Task).where(Task.status.in_(ACTIVE_TASK_STATES))
            )
            active_counts: dict[str, int] = {n.id: 0 for n in eligible_nodes}
            for t in active_res.scalars().all():
                if t.assigned_node_id in active_counts:
                    active_counts[t.assigned_node_id] += 1

            pending_res = await db.execute(
                select(Task)
                .join(Job, Task.job_id == Job.id)
                .options(selectinload(Task.job))
                .where(
                    Task.status == "pending",
                    Job.status.in_(["pending", "running"]),
                )
                .order_by(Task.created_at.asc(), Task.task_index.asc())
            )
            pending_tasks = list(pending_res.scalars().all())
            if not pending_tasks:
                return

            dispatched: list[tuple[Node, Task, Job]] = []
            for task in pending_tasks:
                job = task.job
                candidates = [
                    n
                    for n in eligible_nodes
                    if active_counts[n.id] < self.max_concurrent_per_node
                    # True peer-to-peer: you cannot borrow from (and pay) yourself.
                    and not (job.execution_mode == "peer_borrow" and n.user_id == job.user_id)
                ]
                if not candidates:
                    continue
                candidates.sort(key=lambda n: (active_counts[n.id], -n.cpu_cores, n.id))
                chosen = candidates[0]
                task.assigned_node_id = chosen.id
                task.status = "assigned"
                task.assigned_at = datetime.now(timezone.utc)
                if job.status == "pending":
                    job.status = "running"
                chosen.status = "busy"
                chosen.current_workload = job.workload_type
                active_counts[chosen.id] += 1
                dispatched.append((chosen, task, job))

            await db.commit()

        for chosen, task, job in dispatched:
            sent = await hub.send_to_worker(
                chosen.id,
                {
                    "type": "task_assign",
                    "task_id": task.id,
                    "job_id": job.id,
                    "task_index": task.task_index,
                    "workload_type": job.workload_type,
                    "input_data": task.input_data,
                },
            )
            if not sent:
                await self.handle_task_reject(
                    session_factory, chosen.id, task.id, "Failed to deliver task over WebSocket."
                )
            else:
                await hub.broadcast_to_user(
                    job.user_id, {"type": "job_updated", "job_id": job.id}
                )
                await hub.broadcast_to_user(
                    chosen.user_id, {"type": "node_updated", "node_id": chosen.id}
                )

    # ------------------------------------------------------------------ results
    async def _release_node_if_idle(self, db: AsyncSession, node_id: str, task_id: str) -> Node | None:
        node_res = await db.execute(select(Node).where(Node.id == node_id))
        node = node_res.scalar_one_or_none()
        if node is None:
            return None
        other_active = await db.execute(
            select(Task.id).where(
                Task.assigned_node_id == node_id,
                Task.id != task_id,
                Task.status.in_(ACTIVE_TASK_STATES),
            )
        )
        if other_active.first() is None:
            node.current_workload = None
            if node.status in ("busy", "online", "paused"):
                node.status = idle_status(node)
        return node

    async def _lock_job(self, db: AsyncSession, job_id: str) -> Job | None:
        res = await db.execute(select(Job).where(Job.id == job_id).with_for_update())
        return res.scalar_one_or_none()

    async def handle_task_result(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        node_id: str,
        task_id: str,
        output_data: dict[str, Any],
    ) -> None:
        """Record a task result, verify/aggregate the job when all tasks are done, settle LP."""
        async with session_factory() as db:
            job_id = (
                await db.execute(select(Task.job_id).where(Task.id == task_id))
            ).scalar_one_or_none()
        if job_id is None:
            return

        affected_users: set[str] = set()
        async with self._job_locks[job_id]:
            async with session_factory() as db:
                job = await self._lock_job(db, job_id)
                res = await db.execute(select(Task).where(Task.id == task_id))
                task = res.scalar_one_or_none()
                if job is None or task is None or task.assigned_node_id != node_id:
                    return
                if task.status not in ACTIVE_TASK_STATES:
                    return
                affected_users.add(job.user_id)

                node = await self._release_node_if_idle(db, node_id, task.id)
                if node is not None:
                    affected_users.add(node.user_id)

                now = datetime.now(timezone.utc)
                if job.status in ("cancelled", "failed"):
                    task.status = "cancelled"
                    task.completed_at = now
                else:
                    task.status = "completed"
                    task.output_data = output_data
                    task.completed_at = now
                    task.error_message = None
                    await db.flush()
                    affected_users |= await self._maybe_finalize_job(db, job)
                await db.commit()

        await self._notify(affected_users, job_id)
        self.trigger()

    async def _maybe_finalize_job(self, db: AsyncSession, job: Job) -> set[str]:
        """Update progress; if every task is completed, verify, aggregate and settle LP."""
        all_tasks_res = await db.execute(
            select(Task).where(Task.job_id == job.id).order_by(Task.task_index.asc())
        )
        all_tasks = list(all_tasks_res.scalars().all())
        job.completed_tasks = sum(1 for t in all_tasks if t.status == "completed")
        if job.completed_tasks != job.total_tasks or job.status not in ("pending", "running"):
            return set()

        now = datetime.now(timezone.utc)
        try:
            # Spot-check recomputation can take seconds; keep the event loop free.
            aggregated = await asyncio.to_thread(
                verify_and_aggregate_job,
                job.workload_type,
                job.input_params,
                [(t.input_data, t.output_data or {}) for t in all_tasks],
            )
        except ValueError as exc:
            job.status = "failed"
            job.error_message = f"Verification failed: {exc}"
            job.completed_at = now
            await self._release_reservation(db, job, "verification failure")
            return {job.user_id}

        job.result_data = aggregated
        job.status = "completed"
        job.completed_at = now
        return {job.user_id} | await self._settle_job(db, job, all_tasks)

    async def _settle_job(self, db: AsyncSession, job: Job, all_tasks: list[Task]) -> set[str]:
        """Pay lenders for a verified job. Returns the set of users whose balance changed."""
        affected: set[str] = set()
        node_ids = {t.assigned_node_id for t in all_tasks if t.assigned_node_id}
        node_owners: dict[str, str] = {}
        node_names: dict[str, str] = {}
        if node_ids:
            owners_res = await db.execute(select(Node).where(Node.id.in_(node_ids)))
            for n in owners_res.scalars().all():
                node_owners[n.id] = n.user_id
                node_names[n.id] = n.device_name

        if job.execution_mode == "peer_borrow" and job.lp_cost > 0:
            await record_transaction_idempotent(
                db,
                user_id=job.user_id,
                job_id=job.id,
                transaction_type="spend",
                amount=job.lp_cost,
                idempotency_key=f"spend:job:{job.id}",
                description=f"Paid {job.lp_cost} LP to lenders for {job.workload_type}",
            )
            shares = split_lp_cost(job.lp_cost, len(all_tasks))
        else:
            shares = [job.lp_reward_per_task] * len(all_tasks)

        for t, share in zip(all_tasks, shares):
            owner_id = node_owners.get(t.assigned_node_id or "")
            if not owner_id or share <= 0:
                continue
            affected.add(owner_id)
            source = "paid by borrower" if job.execution_mode == "peer_borrow" else "platform reward"
            await record_transaction_idempotent(
                db,
                user_id=owner_id,
                job_id=job.id,
                task_id=t.id,
                transaction_type="reward",
                amount=share,
                idempotency_key=f"reward:job:{job.id}:task:{t.id}",
                description=(
                    f"Verified {job.workload_type} chunk #{t.task_index + 1} on "
                    f"{node_names.get(t.assigned_node_id or '', 'node')} ({source})"
                ),
            )
        return affected

    async def _release_reservation(self, db: AsyncSession, job: Job, reason: str) -> None:
        if job.execution_mode == "peer_borrow" and job.lp_cost > 0:
            await record_transaction_idempotent(
                db,
                user_id=job.user_id,
                job_id=job.id,
                transaction_type="release",
                amount=job.lp_cost,
                idempotency_key=f"release:job:{job.id}",
                description=f"Released {job.lp_cost} reserved LP after {reason}",
            )

    # ------------------------------------------------------------------ failures
    async def handle_task_failure(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        node_id: str,
        task_id: str,
        error_message: str,
    ) -> None:
        """A worker tried the task and it errored: retry up to max_retries, then fail the job."""
        await self._handle_unsuccessful(session_factory, node_id, task_id, error_message, reject=False)

    async def handle_task_reject(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        node_id: str,
        task_id: str,
        reason: str,
    ) -> None:
        """A worker declined the task (busy/over its resource limits): requeue without
        consuming a retry and cool the node down so another node can pick it up."""
        self._node_cooldown_until[node_id] = time.monotonic() + self.reject_cooldown_seconds
        await self._handle_unsuccessful(session_factory, node_id, task_id, reason, reject=True)

    async def _handle_unsuccessful(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        node_id: str,
        task_id: str,
        message: str,
        *,
        reject: bool,
    ) -> None:
        async with session_factory() as db:
            job_id = (
                await db.execute(select(Task.job_id).where(Task.id == task_id))
            ).scalar_one_or_none()
        if job_id is None:
            return

        affected_users: set[str] = set()
        async with self._job_locks[job_id]:
            async with session_factory() as db:
                await self._lock_job(db, job_id)
                res = await db.execute(
                    select(Task).options(selectinload(Task.job)).where(Task.id == task_id)
                )
                task = res.scalar_one_or_none()
                if task is None or task.assigned_node_id != node_id:
                    return
                if task.status not in ACTIVE_TASK_STATES:
                    return

                node = await self._release_node_if_idle(db, node_id, task.id)
                if node is not None:
                    affected_users.add(node.user_id)

                affected_users.add(task.job.user_id)
                if reject:
                    self._requeue(task, f"Declined by worker: {message}")
                else:
                    await self._apply_task_failure(db, task, message)
                await db.commit()

        await self._notify(affected_users, job_id)
        self.trigger()

    @staticmethod
    def _requeue(task: Task, note: str) -> None:
        task.status = "pending"
        task.assigned_node_id = None
        task.assigned_at = None
        task.error_message = note

    async def _apply_task_failure(self, db: AsyncSession, task: Task, error_message: str) -> None:
        task.retry_count += 1
        task.error_message = error_message
        job = task.job

        if task.retry_count <= self.max_retries and job.status not in ("cancelled", "failed"):
            task.status = "pending"
            task.assigned_node_id = None
            task.assigned_at = None
            return

        now = datetime.now(timezone.utc)
        task.status = "failed"
        task.completed_at = now
        if job.status in ("cancelled", "failed", "completed"):
            return
        job.status = "failed"
        job.error_message = f"Task #{task.task_index + 1} failed: {error_message}"
        job.completed_at = now
        rem_res = await db.execute(
            select(Task).where(
                Task.job_id == job.id,
                Task.id != task.id,
                Task.status.in_(["pending", *ACTIVE_TASK_STATES]),
            )
        )
        for rem in rem_res.scalars().all():
            rem.status = "cancelled"
            rem.completed_at = now
        await self._release_reservation(db, job, "job failure")

    async def _notify(self, users: set[str], job_id: str | None) -> None:
        for uid in users:
            if job_id:
                await hub.broadcast_to_user(uid, {"type": "job_updated", "job_id": job_id})
            await hub.broadcast_to_user(uid, {"type": "points_updated"})
            await hub.broadcast_to_user(uid, {"type": "node_updated"})


scheduler = TaskScheduler()
