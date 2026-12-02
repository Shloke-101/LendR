# LendR

LendR is a peer-to-peer marketplace for spare computing power. Members connect their computers,
share idle CPU and memory with the network, and earn credits for the work those machines complete.
Credits can then be spent to run jobs on other members' machines.

New accounts can't borrow straight away. Each member first has to earn 1,000 credits by contributing
compute. After that, borrowing stays unlocked for good, even if the balance is later spent.

- [How it works](#how-it-works)
- [Tech stack](#tech-stack)
- [System architecture](#system-architecture)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Development and tests](#development-and-tests)
- [Deployment](#deployment)
- [Current limitations](#current-limitations)

## How it works

1. **Register a machine.** In the dashboard, add a machine and copy its connect key.
2. **Run the worker.** The worker is a small Python program. It connects to LendR with the key,
   reports the machine's hardware and sends a heartbeat every five seconds. A machine only shows as
   online while its worker is connected.
3. **Turn on sharing.** The machine appears in the marketplace under an anonymous ID and starts
   receiving tasks. Each task is verified before any credits are paid.
4. **Borrow.** Once you have earned 1,000 credits, you can submit jobs. The cost is held in reserve
   when you submit, paid to the machines that did the work once the result checks out, and refunded
   if the job fails or you cancel it. Your jobs never run on your own machines.

Workers only run a fixed set of built-in workloads (a sum-of-squares computation, a SHA-256 CPU
benchmark and a vector norm calculation). They never execute code sent by other users.

---

## Tech stack

Each choice below is listed with what it does in LendR and why it was picked.

### Frontend: `apps/web`

| Technology | Purpose in LendR | Why |
|---|---|---|
| **React 18** | Builds the dashboard UI: machines, marketplace, jobs, credits, settings | Component model suits a dashboard with many repeated cards, tables and live-updating panels |
| **TypeScript** | Types for every API response and component prop | Catches mismatches between the API's data shapes and the UI at build time |
| **Vite** | Dev server and production bundler | Fast startup and hot reload; its dev proxy forwards `/api` and `/ws` to the API so development mirrors production |
| **Tailwind CSS** (+ `clsx`, `tailwind-merge`, `class-variance-authority`) | Styling and component variants | Utility classes keep the dark theme consistent without a large custom stylesheet; CVA gives typed button/badge variants |
| **React Router 6** | Page routing and deep links (`/jobs/:id`, `/marketplace/:id`, …) | Every machine and job gets a shareable URL |
| **Zustand** | Global session store: token, profile, live-socket state, a change counter | Very small API with no boilerplate; one store is enough for this app's shared state |
| **Axios** | HTTP client with the JWT attached to each request | Interceptors handle the auth header and turn API errors into readable messages in one place |
| **Recharts** | Credit history and activity charts | Declarative React charts with no extra charting setup |
| **lucide-react** | Icons | Lightweight, tree-shakable icon set |
| **Vitest + Testing Library + jsdom** | Frontend unit tests | Shares the Vite config, so tests run against the same build setup as the app |

### Backend coordinator: `services/api`

| Technology | Purpose in LendR | Why |
|---|---|---|
| **Python 3.11** | Language for the API and the worker | One language across server and worker; strong async support |
| **FastAPI** | REST API (`/api/v1/*`), WebSocket endpoints (`/ws/worker`, `/ws/ui`) and interactive docs at `/docs` | Async-first, so thousands of open worker sockets and HTTP requests share one event loop; Pydantic validation and OpenAPI docs come for free |
| **Uvicorn** | ASGI server that runs FastAPI | Standard production server for FastAPI with WebSocket support |
| **SQLAlchemy 2 (async)** | ORM for users, machines, jobs, tasks and the credit ledger | Async sessions fit FastAPI; supports the row locks (`SELECT … FOR UPDATE`) settlement relies on |
| **asyncpg** | PostgreSQL driver | Fastest async PostgreSQL driver for Python |
| **aiosqlite** | SQLite driver for tests | Lets most of the test suite run with no database server |
| **Pydantic 2 / pydantic-settings** | Request/response schemas and environment-based configuration | Strict validation of every input; settings are typed and read from environment variables |
| **python-jose** | Signs and verifies JWT access tokens | Stateless login: the API doesn't need a session store |
| **bcrypt** | Password hashing | Slow, salted hashing designed for passwords |
| **redis-py** | Client for the Redis rate-limit counters | Async client that works with the API's event loop |
| **pytest + pytest-asyncio + httpx** | API tests, including an end-to-end multi-user journey and concurrency tests | httpx drives the ASGI app directly; the journey test runs real workers against a real server |

### Worker agent: `services/worker-agent`

| Technology | Purpose in LendR | Why |
|---|---|---|
| **psutil** | Reads CPU model, threads, RAM, OS, and live CPU/RAM usage | Cross-platform (Windows, macOS, Linux) hardware and usage data from one library |
| **websockets** | Long-lived connection to `/ws/worker` for heartbeats, tasks and results | The server can push tasks to the worker instantly, and the worker only opens outbound connections, so it works behind home routers with no port forwarding |
| **httpx** | The REST `connect` / `disconnect` calls | Async HTTP client that matches the rest of the agent |
| **pydantic-settings** | Worker configuration from flags and environment variables | Same configuration approach as the API |

### Data stores

| Technology | Purpose in LendR | Why |
|---|---|---|
| **PostgreSQL 16** | Source of truth for everything, and also the task queue | Transactions, row locks, `CHECK` constraints and unique keys make the credit ledger safe; using it as the queue avoids running a separate broker |
| **Redis 7** | Fixed-window rate-limit counters (requests per IP, failed logins, registrations) | Fast atomic counters shared across API processes. Not used for anything else: if Redis is down, the API falls back to an in-memory limiter |

### Infrastructure

| Technology | Purpose in LendR | Why |
|---|---|---|
| **Docker + Docker Compose** | Runs the whole stack (postgres, redis, api, web, worker) with health checks | One command to start everything, identical on every machine |
| **nginx** | Serves the built dashboard, proxies `/api`, `/ws` and `/health` to the API, and hosts `/downloads/lendr-worker.zip` | The browser talks to a single origin (no CORS in production), and static files are served efficiently |
| **Caddy** (production) | Public entry point: HTTPS with automatic Let's Encrypt certificates, security headers | Free, automatically renewed TLS with almost no configuration |
| **PowerShell / batch scripts** | `start-backend.ps1`, `start-frontend.ps1`, `start-worker.ps1`, `start-all.bat` | Quick local development on Windows without Docker for the app services |

---

## System architecture

```
                         ┌───────────────── production only ─────────────────┐
 Browser ──HTTPS──▶  Caddy (TLS, headers)  ──▶  nginx "web" container
                                                  │  serves the React app
                                                  │  /api/*   ─┐
                                                  │  /ws/*    ─┼──▶  API (FastAPI + Uvicorn)
                                                  │  /health  ─┘       ├─ REST routers
                                                  │  /downloads/       ├─ WebSocket hub
                                                                       ├─ Scheduler (in-process)
                                                                       └─ Credit ledger
                                                                              │
                                                          PostgreSQL 16 ◀─────┤ (data + task queue)
                                                          Redis 7      ◀──────┘ (rate limits)
                                                                              ▲
            Worker agents on members' computers ── REST connect + WS /ws/worker
```

### Components

#### 1. Web dashboard (`apps/web`)

The user-facing app. Pages: Overview, My Machines, Machine detail, Compute Marketplace, Marketplace
machine detail, My Jobs, Job detail, Credits and Settings, plus sign-in and registration.

- **Session store** (`src/lib/store.ts`) keeps the JWT, the profile and API health, and holds a live
  WebSocket to `/ws/ui`. Each server event increments a counter, and the data hooks
  (`src/hooks/useApi.ts`) refetch when it changes. A 10-second poll is the fallback.
- **API client** (`src/lib/api.ts`) wraps every endpoint.
- In production nginx serves the build; in development the Vite proxy forwards API calls.

#### 2. Coordinator API (`services/api`)

The central service. Everything goes through it: accounts, machines, jobs, scheduling and credits.

| Folder | Purpose |
|---|---|
| `app/routes/` | HTTP and WebSocket endpoints: `auth`, `machines`, `workers`, `marketplace`, `jobs`, `credits`, `network`, `settings`, `ws` |
| `app/schemas/` | Pydantic request and response models |
| `app/models/` | Database tables: `user`, `node`, `job`, `task`, `credits`, `notification`, `user_settings`, `meta` |
| `app/services/` | Business logic: `credits` (ledger), `workloads` (splitting, verification, cost split), `ws_hub` (socket registry), `security` (JWT, bcrypt, HMAC keys), `limits` (rate limits), `views` (response shaping) |
| `app/scheduler/` | `dispatcher.py`: the task scheduler and settlement |
| `app/main.py` | App startup: secret checks, database init, scheduler start, CORS, rate-limit middleware, error handlers, `/health` |

**API endpoints (`/api/v1`)**

| Group | Endpoints |
|---|---|
| auth / users | `POST auth/register`, `POST auth/login`, `GET/PATCH users/me`, `POST users/me/password` |
| machines | `GET/POST machines`, `GET/DELETE machines/{id}`, `POST machines/{id}/sharing`, `POST machines/{id}/key` |
| workers | `POST workers/connect`, `POST workers/disconnect` (header `X-Worker-Key`), WS `/ws/worker` |
| marketplace | `GET marketplace/machines` (filters), `GET marketplace/machines/{id}`, `GET marketplace/workloads` |
| jobs | `GET/POST jobs`, `GET jobs/{id}`, `POST jobs/{id}/cancel` |
| credits | `GET credits/summary`, `GET credits/transactions`, `GET credits/daily` |
| network | `GET network/stats`, `GET notifications`, `POST notifications/read` |
| settings | `GET/PUT settings` |

**WebSocket hub** (`services/ws_hub.py`) tracks two kinds of connection: one socket per worker
machine (a new connection replaces the old one) and the dashboard sockets for each user, which are
used to push live updates. Both authenticate with their first message, so tokens and keys never
appear in URLs or logs.

**Scheduler** (`scheduler/dispatcher.py`) runs every second, or immediately when something changes:

1. **Watchdog:** marks machines offline after about 20 s without heartbeats, requeues their tasks,
   and applies task timeouts and retries.
2. **Dispatch:** assigns pending tasks to connected, sharing machines. Borrowed work goes first. A
   borrow job never runs on the borrower's own machines, and a job aimed at one machine runs only
   there. A machine that declines a task gets a short cooldown.
3. **Contribution tasks:** idle sharing machines receive platform-funded sum-of-squares tasks. This
   is how new members earn their first credits on a network where nobody has credits yet.
4. **Settlement:** when a job's last task finishes, the result is verified and the job is settled
   under a per-job lock and a database row lock.

**Credit ledger** (`services/credits.py`). Every movement is an append-only row of type `earn`,
`reserve`, `spend` or `refund`, and each row has a unique idempotency key (`reserve:job:…`,
`spend:job:…`, `refund:job:…`, `earn:task:…`). That makes it impossible to pay a job twice or to
both pay and refund it. `CHECK (… >= 0)` constraints keep balances from going negative, and no
endpoint lets users write balances.

- **Borrow job:** the cost is reserved at submission. On verified completion it is spent and paid to
  the lenders whose machines ran the tasks (their shares add up exactly to the cost).
- **Platform job:** each verified task earns the machine owner `PLATFORM_REWARD_PER_TASK`.
- On a verification failure, exhausted retries or cancellation, the job is refunded instead.

**Verification.** Sum of squares is checked exactly against a closed-form result. Benchmark and
vector jobs are spot-checked by recomputing one random chunk.

#### 3. Worker agent (`services/worker-agent`)

Runs on each member's computer and turns it into a compute node.

| File | Purpose |
|---|---|
| `main.py` | Command-line entry point (`--key`, `--api-url`, CPU and RAM limits) |
| `agent.py` | Startup: hardware detection, connection retries, clean shutdown |
| `communication.py` | REST connect/disconnect, 5-second heartbeats, receiving tasks, applying server config |
| `hardware.py` | Hardware snapshot and resource-limit checks |
| `executor.py` | Runs only the three allowlisted workloads |

**Worker protocol**

1. `POST /api/v1/workers/connect` with `X-Worker-Key: <machine id>.<secret>` and the hardware
   snapshot. This alone does not make the machine online.
2. Open `/ws/worker` and send `{"type":"auth","key":…}` as the first message.
3. The server marks the machine online and pushes `config` (sharing on/off and resource limits).
4. The worker sends a `heartbeat` every 5 s.
5. For each `task_assign`, the worker sends either `task_reject` (over its limits) or
   `task_started`, followed by `task_result` or `task_error`.

#### 4. Data model (PostgreSQL)

| Table | Contents |
|---|---|
| `users` | Full name, email, bcrypt `password_hash`, `borrow_unlocked_at` (set once, never cleared) |
| `credit_accounts` | One row per user: `available`, `reserved`, `lifetime_earned`, `lifetime_spent` |
| `credit_transactions` | The append-only ledger: type, amount, balances after the movement, unique `idempotency_key` |
| `nodes` | Machines: owner, name, reported hardware, `status`, `is_lending`, HMAC hash of the connect key, `first_connected_at`, `last_heartbeat` |
| `jobs` | `execution_mode` (`platform` or `borrow`), optional `target_node_id`, `credit_cost`, timings, result |
| `tasks` | The chunks of a job: assigned node, status, input/output, retries, timings |
| `notifications`, `user_settings`, `lendr_schema` | Notifications, per-user resource limits, schema version |

### Security

- Workers execute only three allowlisted workloads, and inputs are bounds-checked on both the server
  and the worker.
- Connect keys are random 32-byte tokens, stored as HMAC-SHA256 hashes with a server-side pepper.
  Rotating a key disconnects the old worker.
- Passwords are hashed with bcrypt; sessions use JWTs.
- Login is limited to 10 failed attempts per account per 15 minutes, and registration to 10 per IP
  address per hour.
- The marketplace exposes only anonymised IDs and hardware.
- Outside `APP_ENV=development`, the API refuses to start with the default secrets.
- In production only Caddy (ports 80 and 443) is reachable from the internet.

---

## Getting started

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine with
the Compose plugin).

```bash
git clone https://github.com/Shloke-101/LendR.git
cd LendR
cp .env.example .env
docker compose up --build -d
```

Open http://localhost:3000 and create an account. The API listens on http://localhost:8000, with
interactive docs at http://localhost:8000/docs.

### Connecting a machine

Go to **My Machines → Add machine** and copy the connect key. The key is only shown once; you can
generate a new one from the machine's page later.

Run a worker inside Docker:

```bash
docker compose run --rm -e LENDR_CONNECT_KEY=<key> worker
```

Or run it directly on any computer with Python 3.11 or newer. This shares that computer's real
hardware, whereas a worker inside Docker reports the Docker VM's CPU and memory.

```bash
cd services/worker-agent
pip install -r requirements.txt
python main.py --key <key> --api-url http://localhost:3000
```

The dashboard also offers the worker as a download (`/downloads/lendr-worker.zip`), so people
connecting to your instance don't need a copy of this repository.

Once the machine shows as online, switch on **Sharing**. To try borrowing end to end, create a
second account and connect a second worker, because a job is never sent to its owner's machines.

To stop everything:

```bash
docker compose down        # keeps your data
docker compose down -v     # also deletes the database
```

## Configuration

Settings are read from environment variables. Docker Compose picks them up from `.env`; see
[`.env.example`](.env.example) for the full list.

| Variable | Default | Description |
|---|---|---|
| `JWT_SECRET_KEY`, `NODE_TOKEN_PEPPER` | development values | Must be set to long random strings when `APP_ENV` is not `development`. The API will not start otherwise. |
| `BORROW_UNLOCK_THRESHOLD` | `1000` | Lifetime credits a member must earn before borrowing |
| `PLATFORM_REWARD_PER_TASK` | `50` | Credits paid for each verified contribution task |
| `BORROW_CREDITS_PER_TASK` | `10` | Price per task when borrowing; paid to the lending machine's owner |
| `PLATFORM_TASKS_ENABLED` | `true` | Send idle sharing machines contribution tasks so members can earn their first credits |
| `PLATFORM_TASK_INTERVAL_SECONDS` | `5` | Minimum gap between contribution tasks for one machine |
| `API_PORT`, `WEB_PORT` | `8000`, `3000` | Ports published by Docker Compose |
| `LENDR_CONNECT_KEY` | empty | Connect key for the Compose `worker` service |

## Development and tests

Run PostgreSQL and Redis in Docker and the rest directly on your machine (Windows scripts shown):

```powershell
docker compose -f infrastructure/docker-compose.yml up -d
.\start-backend.ps1                 # API on http://localhost:8000
.\start-frontend.ps1                # Dashboard on http://localhost:5173
.\start-worker.ps1 -Key <key>
```

The Vite dev server proxies `/api` and `/ws` to the API. Workers started with `start-worker.ps1`
connect to the API directly on port 8000.

Run the tests from the repository root, with each Python service's dependencies installed:

```bash
(cd services/api && python -m pytest -q)            # API, including an end-to-end multi-user test
(cd services/worker-agent && python -m pytest -q)   # worker
(cd apps/web && npm test && npm run build)          # dashboard
```

The API tests use SQLite by default. The concurrency tests need PostgreSQL and are skipped
otherwise. To run them, start a throwaway database (it is wiped before every test):

```bash
docker run -d --name lendr-testdb -p 55432:5432 \
  -e POSTGRES_USER=lendr -e POSTGRES_PASSWORD=test -e POSTGRES_DB=lendr_test postgres:16-alpine
cd services/api
TEST_DATABASE_URL=postgresql+asyncpg://lendr:test@localhost:55432/lendr_test python -m pytest -q
```

### Project layout

```
apps/web/               React, TypeScript, Vite and Tailwind dashboard
services/api/           FastAPI coordinator: REST API, WebSockets, scheduler, credit ledger
services/worker-agent/  Python worker that runs on members' computers
deploy/                 Caddy configuration for production
infrastructure/         PostgreSQL and Redis for local development
```

## Deployment

`docker-compose.prod.yml` runs the full stack on one Linux server behind Caddy. Only ports 80 and
443 are exposed; PostgreSQL, Redis and the API stay on the internal Docker network. Members run the
worker on their own computers, so no worker runs on the server.

1. **Server:** Ubuntu 24.04 with at least 2 GB of RAM (1 GB can run out of memory during the build).
2. **Domain:** point an A record at the server's IP, or use the free `<ip-with-dashes>.sslip.io`
   name (for example `203-0-113-10.sslip.io`).
3. **Prepare the server:**
   ```bash
   curl -fsSL https://get.docker.com | sh
   ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw --force enable
   git clone https://github.com/Shloke-101/LendR.git /opt/lendr && cd /opt/lendr
   ```
4. **Secrets:** `cp .env.production.example .env`, then set `DOMAIN` (no `https://`), `ACME_EMAIL`,
   and `JWT_SECRET_KEY`, `NODE_TOKEN_PEPPER` and `POSTGRES_PASSWORD` to separate values from
   `openssl rand -hex 32`. The stack refuses to start if any are missing.
5. **Start:**
   ```bash
   docker compose -f docker-compose.prod.yml up -d --build
   curl https://<your-domain>/health
   ```
   Caddy requests the certificate on the first visit; wait a minute if it isn't ready.

Members then create an account, add a machine, and run the worker on their computer with
`--api-url https://<your-domain>`. The add-machine dialog shows the exact commands.

**Operations** (run in `/opt/lendr`):

| Task | Command |
|---|---|
| Status | `docker compose -f docker-compose.prod.yml ps` |
| API logs | `docker compose -f docker-compose.prod.yml logs -f api` |
| Update | `git pull && docker compose -f docker-compose.prod.yml up -d --build` |
| Back up | `docker compose -f docker-compose.prod.yml exec -T postgres pg_dump -U lendr lendr \| gzip > ~/lendr-$(date +%F).sql.gz` |
| Restore | `gunzip -c <backup>.sql.gz \| docker compose -f docker-compose.prod.yml exec -T postgres psql -U lendr lendr` |
| Reset (deletes all data) | `docker compose -f docker-compose.prod.yml down -v` |

**Troubleshooting**

| Symptom | Check |
|---|---|
| Certificate error | `DOMAIN` must match the address you open exactly, DNS must point at the server, and ports 80/443 must be open. See `logs caddy` |
| Containers keep restarting | `logs api`; usually a missing or wrong value in `.env` |
| A machine never shows Online | The worker must use `--api-url https://<your-domain>`. "Connect key rejected" means a mistyped or regenerated key |

## Current limitations

LendR is an early version. Before relying on it with real users, be aware that:

- **No database migrations.** Schema changes recreate the database in development; other
  environments refuse to start on a schema mismatch. Back up before updating.
- **Single API instance.** The scheduler and WebSocket hub run in one process. The ledger stays
  correct with several instances (row locks and unique keys), but dispatch and live events assume one.
- **Contribution-task rewards are platform-funded and uncapped**, with no anti-farming limit.
- **CPU only.** GPUs are detected and listed, but every workload runs on the CPU.
- **Spot-check verification** for benchmark and vector jobs, and no reputation system.
- **Logout is client-side.** JWTs aren't revoked on the server, and there is no email verification
  or password reset.
- **Platform job rows accumulate**; there's no cleanup job yet.
- **Desktop app** (a Tauri shell around the dashboard and worker) is planned but not started.
