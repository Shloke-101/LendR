# LendR Development Status

Last Updated: 2026-11-30

## Stage Progress

- **Stage 1 (Repository setup, frontend foundation, Docker, PostgreSQL, Redis, FastAPI health endpoint)**: **Completed**
- **Stage 2 (Authentication, database models, and API integration)**: **Completed**
- **Stage 3 (Hardware detection and worker registration)**: **Completed**
- **Stage 4 (WebSocket communication and heartbeat)**: **Completed**
- **Stage 5 (Task queue and scheduler)**: **Completed**
- **Stage 6 (Real computational workload execution)**: **Completed**
- **Stage 7 (Result aggregation and verification)**: **Completed**
- **Stage 8 (LendR Points ledger and rewards)**: **Completed**
- **Stage 9 (Dashboard integration and live updates)**: **Completed**
- **Stage 10 (Testing, bug fixing, documentation, and local deployment)**: **Completed & Verified on Localhost**

## Implemented Capabilities

1. **Backend (`services/api`)**:
   - SQLAlchemy ORM models (`users`, `nodes`, `jobs`, `tasks`, `points_transactions`, `user_settings`).
   - Bcrypt password hashing, JWT authentication (`/api/v1/auth/register`, `/api/v1/auth/login`, `/api/v1/users/me`), and HMAC-SHA256 worker node credentials.
   - Node registry & heartbeat endpoints (`/api/v1/nodes/register`, `/api/v1/nodes/me`, `/api/v1/nodes/heartbeat`, `/api/v1/nodes/disconnect`, `/api/v1/nodes`, `/api/v1/nodes/{id}/lending`).
   - Allowlisted workloads (`parallel_sum_squares`, `cpu_benchmark`, `batch_numerical`), deterministic chunk splitting, closed-form sum-of-squares verification, and job cancellation (`/api/v1/jobs`, `/api/v1/jobs/{id}`, `/api/v1/jobs/{id}/cancel`, `/api/v1/marketplace/workloads`).
   - Background `TaskScheduler` with Redis queue push + DB source of truth, load-balanced WebSocket dispatch, stale-node detection, task timeout/retry handling, and atomic result aggregation.
   - Auditable `points_transactions` ledger with `idempotency_key` uniqueness preventing duplicate rewards, separation of spendable/lifetime earned/lifetime spent/reserved balances, and 1,000 lifetime LP borrowing unlock enforcement.
   - Settings (`GET/PUT /api/v1/settings`) and Dashboard summary (`GET /api/v1/dashboard/summary`), plus authenticated `/ws/worker` and `/ws/ui` WebSocket endpoints.
2. **Worker Agent (`services/worker-agent`)**:
   - Real hardware detection via `psutil` (`cpu_model`, `cpu_cores`, `total_ram`, `available_ram`, `cpu_usage`, `ram_usage`, OS, optional informational GPU query).
   - Resource limit guardrails (`max_cpu_percent`, `max_ram_percent`, battery check).
   - Isolated temp-directory execution (`tempfile.TemporaryDirectory`) for allowlisted mathematical workloads with automatic cleanup and zero arbitrary shell execution.
   - Outbound authenticated WebSocket client with periodic heartbeats and exponential backoff reconnection.
3. **Frontend (`apps/web`)**:
   - Dark-mode fintech/developer-infrastructure UI with Auth flow, Overview (KPIs, 1,000 LP progress bar, Recharts earnings & task charts, ledger activity, infra health), My Compute (live hardware stats, START/STOP LENDING toggle, network pool), Jobs (submit/cancel/inspect tasks), Marketplace, Points, and Settings.
4. **Local DX & Scripts**:
   - `start-backend.ps1`, `start-frontend.ps1`, `start-worker.ps1`, `start-all.bat`, `START_COMMANDS.txt`, `infrastructure/docker-compose.yml`, `.env.example`, and `README.md`.

## Fixes — 2026-11-30

Peer-to-peer lending and credit:
- Peer-borrow LP now **moves from borrower to lenders**. Before, it was destroyed, and lenders were paid newly created LP at a flat rate, so a benchmark job created extra LP (cost 8/chunk, paid 10/chunk).
- Peer-borrow jobs never run on the borrower's own machines.
- `cpu_benchmark` and `batch_numerical` results are now spot-checked. Before, any output was accepted and paid.
- Balance checks and reservations are serialised per user, so concurrent submissions can't overspend.

Scheduling and reliability:
- A worker over its CPU/RAM limits now declines the task. The task is requeued without using a retry and the node cools down. Before, three refusals failed the whole job: this is what failed the earlier job with "RAM 96.8% > 70%".
- Fixed a race where two chunks finishing at the same time left a job stuck in "running" forever. A watchdog now finalises such jobs.
- After a coordinator restart, nodes without a live connection are marked offline and their tasks requeued.
- Lending pause/resume is consistent across busy/idle/re-register. Dashboard Settings limits are pushed to workers live.
- Removed the Redis task list, which was written to but never read (36 orphaned IDs cleared). PostgreSQL is the queue.
- The worker no longer blocks its event loop on hardware sampling. Default RAM limit raised from 70% to 90%.

Dashboard:
- Live updates are debounced and reconnect automatically. Before, each event re-fetched 8 endpoints, plus a 5s poll, which ran into the 120/min rate limit (now 600/min).
- The Jobs page shows peer-borrow cost, refund rules, peers online, and why tasks are waiting.

Environment:
- Removed build output (`dist/`, `tsbuildinfo`), caches, an empty root `package-lock.json`, an unused page component, and the unused `passlib` dependency.
- Local `.env` now has random secrets. The README now has the full startup instructions (`START_COMMANDS.txt` is outdated).

## Verification

- Backend: 14 tests, including peer-borrow settlement, declined-task requeue, spot-check forgery detection, and the concurrent-completion race. Worker: 4 tests. Frontend: 2 tests, typecheck, build.
- Live stack (Docker Postgres/Redis, API, 3 workers on 3 accounts): the borrower earned 1,280 LP on their own machine, which unlocked borrowing. A peer job while lenders were paused stayed pending and its cancellation refunded 40 LP. A peer job cost 80 LP and paid 40 + 40 to the two lenders, never using the borrower's machine. Benchmark and batch jobs verified.
