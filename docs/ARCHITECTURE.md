# LendR — Architecture & Implementation Plan

## 1. System Overview

LendR is a distributed computing platform built around the loop **LEND → EARN → BORROW**:
- **LEND**: Users run a Python Worker Agent on trusted machines, detect local CPU/RAM specifications, and toggle lending (`START LENDING`) over an outbound authenticated WebSocket connection.
- **EARN**: The central FastAPI coordinator splits computational jobs into independent, deterministic tasks, schedules them to eligible online worker nodes, verifies returned results, and credits **LendR Points (LP)** via an auditable, idempotent ledger.
- **BORROW**: Users who reach **1,000 lifetime LP** unlock peer borrowing to submit computational jobs executed across the network. (Before 1,000 lifetime LP, users can earn LP on platform-owned workloads and explore a controlled demo job workflow.)

> **Security Boundary (MVP Scope)**
> This MVP targets **controlled, predefined workloads on computers you own or explicitly trust**. Workers never accept arbitrary shell commands, scripts, or untrusted binaries. Docker containers alone are not treated as a sandbox for arbitrary public untrusted code execution.

---

## 2. Monorepo Structure

```text
LendR/
├── apps/
│   ├── web/                     # React + TypeScript + Vite + Tailwind + shadcn/ui + Recharts
│   └── desktop/                 # Reserved for optional Tauri desktop wrapper
├── services/
│   ├── api/                     # FastAPI backend, SQLAlchemy models, scheduler, WS hub, Pytest
│   │   └── app/
│   │       ├── main.py
│   │       ├── config.py
│   │       ├── database.py
│   │       ├── models/
│   │       ├── schemas/
│   │       ├── routes/
│   │       ├── services/
│   │       └── scheduler/
│   └── worker-agent/            # Python worker agent (psutil, asyncio, websockets)
│       ├── main.py
│       ├── agent.py
│       ├── hardware.py
│       ├── executor.py
│       ├── communication.py
│       └── config.py
├── infrastructure/
│   └── docker-compose.yml       # PostgreSQL 16 + Redis 7 with persistent volumes
├── docs/
│   ├── ARCHITECTURE.md
│   └── DEVELOPMENT_STATUS.md
├── start-backend.ps1
├── start-frontend.ps1
├── start-worker.ps1
├── .env.example
├── .gitignore
└── README.md
```

---

## 3. Component Architecture

```text
+-----------------------+         HTTP / REST + WS          +---------------------------+
|   React Web App       | <-------------------------------> |     FastAPI Backend       |
|   (apps/web)          |     JWT Auth + Live Updates       |     (services/api)        |
+-----------------------+                                   +-------------+-------------+
                                                                          |
                                                  +-----------------------+-----------------------+
                                                  |                                               |
                                        +---------v---------+                           +---------v---------+
                                        |    PostgreSQL     |                           |       Redis       |
                                        | Users, Nodes,     |                           | Health check      |
                                        | Jobs, Tasks,      |                           | Heartbeat TTL,    |
                                        | Points Ledger     |                           | Pub/Sub Events    |
                                        +-------------------+                           +-------------------+
                                                                          ^
                                                                          | Outbound Authenticated WS
                                                                          | (No public worker ports)
                                                            +-------------+-------------+
                                                            |   Python Worker Agent(s)  |
                                                            |  (services/worker-agent)  |
                                                            | psutil + bounded executor |
                                                            +---------------------------+
```

### 3.1 Frontend (`apps/web`)
- **Stack**: React, TypeScript, Vite, Tailwind CSS, shadcn/ui-style accessible primitives, Lucide React, Axios, Zustand, Recharts, Vitest.
- **Navigation**:
  - Sidebar: `Overview`, `My Compute`, `Jobs`, `Marketplace`, `Points`, `Settings`.
  - Top bar: LendR logo, live network/API connection status, notifications, user profile.
- **Data Policy**: All node specs, balances, jobs, and transactions come from real backend APIs and WebSocket updates. Any demonstration presets/rate previews are explicitly labeled as demonstration data.

### 3.2 Backend (`services/api`)
- **Stack**: Python, FastAPI, SQLAlchemy 2.x, Pydantic v2, PostgreSQL (`psycopg`), Redis (`redis.asyncio`), WebSockets, Pytest.
- **Core Modules**:
  - `auth`: PBKDF2/Argon2/bcrypt password hashing, JWT user sessions, signed/hashed device credentials for workers.
  - `nodes`: Node registration, hardware telemetry, heartbeat tracking, stale-node timeout detection, disconnect handling.
  - `jobs` & `tasks`: Predefined workload submission (`parallel_sum_squares`, `cpu_benchmark`, `batch_numerical`), deterministic chunk splitting, task status lifecycle (`pending` -> `assigned` -> `running` -> `completed` / `failed`), retries & timeouts.
  - `scheduler`: Dispatches pending tasks (PostgreSQL is the queue) to connected, lending worker nodes over their WebSocket, one task per node at a time. Handles timeouts, declined tasks (requeued without a retry, node cooled down), worker disconnects (requeued), and per-job serialised result handling so the final chunk always triggers verification exactly once. A watchdog finalises any job whose chunks are all done.
  - `points`: Double-entry-style auditable `points_transactions` ledger separating spendable balance, lifetime earned, lifetime spent, and reserved balance, with DB unique/transactional idempotency keys preventing duplicate rewards.
  - `monitoring`: `/health` endpoint verifying API liveness plus PostgreSQL and Redis readiness.

### 3.3 Worker Agent (`services/worker-agent`)
- **Stack**: Python, `psutil`, `asyncio`, `websockets`, `httpx`.
- **Responsibilities**:
  - Detect hardware (`cpu_model`, `cpu_cores`, `total_ram`, `available_ram`, `cpu_usage`, `ram_usage`, OS; GPU informational only if safely queryable).
  - Register via authenticated REST API and establish an **outbound authenticated WebSocket** connection (no listening ports).
  - Send periodic heartbeats with live telemetry.
  - Enforce local resource limits (CPU %, RAM MB, idle/battery/temperature guards).
  - Execute strictly allowlisted mathematical workloads in isolated temporary directories and clean up immediately.
  - Auto-reconnect with exponential backoff on network interruptions.

---

## 4. Database Schema (PostgreSQL)

1. **`users`**: `id`, `email`, `password_hash`, `created_at`
2. **`nodes`**: `id`, `user_id`, `device_name`, `operating_system`, `cpu_model`, `cpu_cores`, `total_ram`, `available_ram`, `status`, `last_heartbeat`, `created_at` (plus credential hash / capability metadata as needed)
3. **`jobs`**: `id`, `user_id`, `workload_type`, `status`, `total_tasks`, `completed_tasks`, `created_at`, `completed_at` (plus workload parameters & aggregated result)
4. **`tasks`**: `id`, `job_id`, `assigned_node_id`, `status`, `input_data`, `output_data`, `created_at`, `completed_at`
5. **`points_transactions`**: `id`, `user_id`, `job_id`, `transaction_type`, `amount`, `created_at` (plus idempotency constraint to prevent duplicate rewards)

---

## 5. Distributed Workload Engine (`parallel_sum_squares`)

1. A user submits a range `[start, end]` and chunk count (or chunk size).
2. Backend validates input bounds and splits `[start, end]` into deterministic contiguous sub-ranges `[a_i, b_i]`.
3. Scheduler assigns sub-ranges to online workers over WebSocket.
4. Each worker computes `sum(x * x for x in range(a_i, b_i + 1))` using bounded worker logic and returns `{task_id, partial_sum, checksum/metadata, duration_ms}`.
5. Backend verifies coverage of all chunks, checks against mathematical invariants (closed-form formula verification for `sum_squares`), aggregates `total_sum`, marks the job `completed`, and credits LP atomically.
6. Disconnected-worker and declined tasks are requeued without consuming a retry; timed-out or errored tasks are retried up to `MAX_TASK_RETRIES`, after which the job fails. Failed or cancelled jobs pay no one and release any reserved LP.

`cpu_benchmark` and `batch_numerical` have no closed form, so the coordinator recomputes one randomly chosen chunk per job (spot check); a mismatch fails the job and nobody is paid.

---

## 5b. Credit Model (LendR Points)

| Mode | Who pays | Who is paid | Runs on |
|---|---|---|---|
| `platform_earn` | Nobody (platform-funded) | Each verified chunk pays its node owner `DEMO_LP_REWARD_PER_TASK` LP | Any lending node |
| `demo_borrow` | Nobody (free trial) | Same as `platform_earn` | Any lending node |
| `peer_borrow` | Borrower: `lp_cost` (10/8/9 LP per chunk by workload), reserved at submit | The lenders whose nodes ran the chunks, `lp_cost` split exactly per chunk | **Other users' nodes only** |

Ledger entries: `reward` (earned), `reserve` / `release` (hold and refund), `spend` (settled). Spendable = earned - spent - reserved. Borrowing unlocks at `BORROW_UNLOCK_THRESHOLD_LP` lifetime earned. Balance check and reservation are serialised per user so concurrent submissions cannot overspend.

---

## 6. Staged Implementation Plan

- **Stage 1**: Repository setup, architecture docs, Docker Compose (PostgreSQL & Redis), `.env.example`, FastAPI `/health` service + Pytest, React + Vite + Tailwind + shadcn/ui foundation + Vitest.
- **Stage 2**: Authentication, PostgreSQL SQLAlchemy models, migrations/schema init, user & auth API endpoints + frontend auth integration.
- **Stage 3**: Hardware detection (`psutil`), node registration APIs, My Compute node integration.
- **Stage 4**: Outbound authenticated WebSocket communication, heartbeats, disconnect/stale detection, live status in UI.
- **Stage 5**: Database-backed task queue, scheduler, task assignment, timeouts, and retry handling.
- **Stage 6**: Real computational workload execution (`parallel_sum_squares` + predefined marketplace workloads) in worker agent.
- **Stage 7**: Result aggregation, mathematical verification, and live job progress in UI.
- **Stage 8**: LendR Points ledger, atomic idempotent rewards, 1,000 LP borrowing unlock rule, Points & Marketplace UI integration.
- **Stage 9**: Full dashboard charts (Recharts), Settings persistence/enforcement, WebSocket live UI updates.
- **Stage 10**: Multi-worker distributed end-to-end tests, PowerShell startup scripts (`start-backend.ps1`, `start-frontend.ps1`, `start-worker.ps1`), README, final audit.

