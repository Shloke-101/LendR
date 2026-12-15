# LendR

LendR is a peer-to-peer marketplace for spare computing power. Members connect their computers,
lend idle CPUs and GPUs at a price they set, and earn credits for the work those machines complete.
Credits buy real services that run split across many members' machines at once: video encoding,
Blender rendering, photo batches, speech-to-text and machine-learning training. A whole machine can
also be rented by the hour, and friends can share machines privately in a circle.

New accounts can't borrow straight away. Each member first has to earn 1,000 credits by contributing
compute. After that, borrowing stays unlocked for good, even if the balance is later spent.

- [How it works](#how-it-works)
- [Services](#services)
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
4. **Set your listing.** Choose a price (a multiplier of the market rate, such as 0.8× or 1.5×),
   whether the whole machine can be rented by the hour, whether it is public or shared only with
   one circle, and which services it accepts. How high you can price depends on the machine's
   [device tier](#device-tiers): a low-spec laptop can charge at most the market rate.
5. **Run a job.** Once you have earned 1,000 credits, pick a service, upload your file and get a
   quote. You choose the most you will pay (Economy ≤ 1×, Standard ≤ 1.5×, Priority ≤ 3×); that
   amount is reserved, each task is charged at the price of the machine that actually ran it, and
   the rest is refunded. Everything is refunded if the job fails or you cancel it. Your jobs never
   run on your own machines.
6. **Or rent a machine.** Book a whole machine for N hours at its owner's hourly rate. It then runs
   only your jobs, with no per-task charge, and you pay only for the minutes used.

Workers only run LendR's built-in workloads. Tasks carry parameters, never code, and Blender and
FFmpeg run in a locked-down container (no network, read-only, no capabilities) when Docker is
available.

## Services

Each service is a workload plugin (`backend/app/workloads/`) that splits the job, verifies the
results and merges them; the worker runs its part (`worker/runners.py`).

| Service | Splits by | Market rate | Lender needs | Verification | You get |
|---|---|---|---|---|---|
| **Video encoding** | Time segments, then one join | 4 credits / minute | FFmpeg (bundled) | Each segment's length checked against its slot; joined video must match the source | One MP4 (H.264 or H.265) and a poster |
| **3D rendering (Blender)** | Frame ranges | 5 credits / frame | Blender (runner container), GPU recommended | A random frame re-rendered on another owner's machine; a third machine breaks ties | All frames (PNG zip), thumbnails, MP4 preview |
| **Image batch processing** | Groups of images | 1 credit / image | Pillow | Every file checked; one random image re-processed by LendR and compared pixel by pixel | A zip of processed images and previews |
| **Speech-to-text** | Audio segments | 3 credits / minute | FFmpeg + faster-whisper | A random segment transcribed again on another owner's machine; texts must match ≥ 75% | `.txt`, `.srt` subtitles, timestamped JSON |
| **ML: hyperparameter sweep** | One model per setting | 1 credit / training unit | NumPy | Every model scored on a validation set lenders never see; each reported loss recomputed | Leaderboard, loss curves, best model |
| **ML: distributed training** | Data shards × rounds | 1 credit / training unit | NumPy | Outlier updates rejected each round (robust averaging); every round scored on the hidden validation set | Trained model and per-round history |
| Maths and benchmarks | Number ranges | 10 credits / task | Python | Exact or spot-checked recomputation | A verified number |

Distributed training follows the low-communication (DiLoCo-style) approach: each machine trains its
own copy on its own shard for many local steps, uploads only the weight change, and the coordinator
averages accepted changes with an outer Nesterov-momentum step, so home internet connections are
enough. The browser reads video and audio durations, so the coordinator never needs FFmpeg.

---

## Tech stack

Each choice below is listed with what it does in LendR and why it was picked.

### Frontend: `frontend/`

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

### Backend coordinator: `backend/`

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
| **NumPy** | Coordinator side of ML jobs: data preparation, scoring models on the hidden validation set, averaging training rounds | Fast array maths with no heavy ML framework on the server |
| **Pillow** | Spot-checking image batches and Blender frames, making preview thumbnails | The standard Python imaging library; the same code runs on the worker, so outputs can be compared exactly |
| **python-multipart** | Parses file uploads (job inputs, worker outputs) | Required by FastAPI for multipart forms, streamed to disk |
| **pytest + pytest-asyncio + httpx** | API tests, including an end-to-end multi-user journey and concurrency tests | httpx drives the ASGI app directly; the journey test runs real workers against a real server |

### Worker agent: `worker/`

| Technology | Purpose in LendR | Why |
|---|---|---|
| **psutil** | Reads CPU model, threads, RAM, OS, and live CPU/RAM usage | Cross-platform (Windows, macOS, Linux) hardware and usage data from one library |
| **websockets** | Long-lived connection to `/ws/worker` for heartbeats, tasks and results | The server can push tasks to the worker instantly, and the worker only opens outbound connections, so it works behind home routers with no port forwarding |
| **httpx** | The REST `connect` / `disconnect` calls | Async HTTP client that matches the rest of the agent |
| **pydantic-settings** | Worker configuration from flags and environment variables | Same configuration approach as the API |
| **NumPy** | Trains the ML workloads (a small built-in neural-network trainer, `ml_core.py`) | Works on any machine with no GPU drivers or large frameworks; identical code on the coordinator makes results checkable |
| **Pillow** | Image batch processing | Deterministic, so the coordinator can re-run one image and compare |
| **FFmpeg** (via `imageio-ffmpeg`, or the system's) | Video encoding, joining segments, cutting audio for transcription | The standard media tool; the pip package bundles a binary so lenders don't have to install it |
| **Blender** (in the runner image) | 3D rendering | Industry-standard open-source renderer, run headless with scripts in the scene disabled |
| **faster-whisper** (optional) | Speech-to-text | Open Whisper models running fast on CPU or GPU; machines without it simply aren't offered transcription |
| **Docker** (optional) | The `lendr/runner` sandbox for Blender and FFmpeg | Isolates untrusted media files: no network, read-only filesystem, no Linux capabilities, process limit |

### Data stores

| Technology | Purpose in LendR | Why |
|---|---|---|
| **PostgreSQL 16** | Source of truth for everything, and also the task queue | Transactions, row locks, `CHECK` constraints and unique keys make the credit ledger safe; using it as the queue avoids running a separate broker |
| **Redis 7** | Fixed-window rate-limit counters (requests per IP, failed logins, registrations) | Fast atomic counters shared across API processes. Not used for anything else: if Redis is down, the API falls back to an in-memory limiter |
| **File storage** (`STORAGE_DIR`, a Docker volume) | Job inputs, task outputs, results and previews, stored by SHA-256 | Content addressing deduplicates re-uploads; workers and browsers fetch files through short-lived signed URLs. The interface is what an S3/MinIO backend would implement |

### Infrastructure

| Technology | Purpose in LendR | Why |
|---|---|---|
| **Docker + Docker Compose** | Runs the whole stack (postgres, redis, api, web, worker) with health checks | One command to start everything, identical on every machine |
| **nginx** | Serves the built dashboard, proxies `/api`, `/ws` and `/health` to the API, and hosts `/downloads/lendr-worker.zip` | The browser talks to a single origin (no CORS in production), and static files are served efficiently |
| **Caddy** (production) | Public entry point: HTTPS with automatic Let's Encrypt certificates, security headers | Free, automatically renewed TLS with almost no configuration |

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
                                                          Redis 7      ◀──────┤ (rate limits)
                                                          File storage ◀──────┘ (inputs, outputs, results)
                                                                              ▲
            Worker agents on members' computers ── REST connect + WS /ws/worker
                                                 ── signed URLs: download inputs, upload outputs
```

### Components

#### 1. Web dashboard (`frontend/`)

The user-facing app. Pages: Overview, Compute Marketplace (Services and Machines tabs), New job
(service picker, file upload, settings, speed tier and a live quote), My Jobs, Job detail (phases,
per-task prices, downloads, previews, video player, ML leaderboard and training charts), Rentals,
My Machines, Machine detail (with the marketplace listing editor), Circles, Credits and Settings,
plus sign-in and registration.

- **Session store** (`src/lib/store.ts`) keeps the JWT, the profile and API health, and holds a live
  WebSocket to `/ws/ui`. Each server event increments a counter, and the data hooks
  (`src/hooks/useApi.ts`) refetch when it changes. A 10-second poll is the fallback.
- **API client** (`src/lib/api.ts`) wraps every endpoint.
- In production nginx serves the build; in development the Vite proxy forwards API calls.

#### 2. Coordinator API (`backend/`)

The central service. Everything goes through it: accounts, machines, jobs, scheduling and credits.

| Folder | Purpose |
|---|---|
| `app/routes/` | HTTP and WebSocket endpoints: `auth`, `machines`, `workers`, `marketplace`, `jobs`, `files`, `rentals`, `circles`, `credits`, `network`, `settings`, `ws` |
| `app/schemas/` | Pydantic request and response models |
| `app/models/` | Database tables: `user`, `node`, `job`, `task`, `asset`, `rental`, `circle`, `credits`, `notification`, `user_settings`, `meta` |
| `app/workloads/` | The service plugins: `base` (interface), `video`, `blender`, `image_batch`, `transcribe`, `ml_jobs`, `math_jobs`, plus `image_ops` and `ml_core` shared with the worker |
| `app/services/` | Business logic: `credits` (ledger), `jobengine` (plans, phases, results), `storage` (files and signed URLs), `rentals`, `workloads` (maths helpers), `ws_hub` (socket registry), `security` (JWT, bcrypt, HMAC keys), `limits` (rate limits), `views` (response shaping) |
| `app/scheduler/` | `dispatcher.py`: the task scheduler and settlement |
| `app/main.py` | App startup: secret checks, database init, scheduler start, CORS, rate-limit middleware, error handlers, `/health` |

**API endpoints (`/api/v1`)**

| Group | Endpoints |
|---|---|
| auth / users | `POST auth/register`, `POST auth/login`, `GET/PATCH users/me`, `POST users/me/password` |
| machines | `GET/POST machines`, `GET/DELETE machines/{id}`, `POST machines/{id}/sharing`, `POST machines/{id}/key`, `PUT machines/{id}/listing` |
| workers | `POST workers/connect`, `POST workers/disconnect` (header `X-Worker-Key`), WS `/ws/worker` |
| marketplace | `GET marketplace/workloads` (the service catalogue), `GET marketplace/machines` (capability, price, rentable, sort filters), `GET marketplace/machines/{id}` |
| jobs | `POST jobs/quote`, `GET/POST jobs`, `GET jobs/{id}`, `GET jobs/{id}/outputs`, `POST jobs/{id}/cancel` |
| files | `POST assets` (upload an input), `GET files/{id}?exp&sig` (signed download), `POST files?token=…` (worker upload bound to one task) |
| rentals | `GET/POST rentals`, `POST rentals/{id}/end` |
| circles | `GET/POST circles`, `POST circles/join`, `POST circles/{id}/invite`, `POST circles/{id}/leave` |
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
   machine must have every capability the task needs, be priced at or below the job's maximum
   rate, accept that service, and satisfy circle rules; a rented machine runs only its renter's
   jobs; verification copies go to a machine with a different owner. Economy jobs prefer cheap
   machines, Priority jobs prefer GPUs and more cores. The task's price is fixed at assignment.
3. **Contribution tasks:** idle sharing machines receive platform-funded sum-of-squares tasks. This
   is how new members earn their first credits on a network where nobody has credits yet.
4. **Phases:** when every open task of a job is done, the workload's `advance` step verifies the
   outputs and either queues the next phase (a merge, a verification copy, a tie-break, the next
   training round) or returns the final result and files.
5. **Settlement:** on the final result the job is settled under a per-job lock and a database row
   lock. Expired rentals are settled on the same loop.

**Credit ledger** (`services/credits.py`). Every movement is an append-only row of type `earn`,
`reserve`, `spend` or `refund`, and each row has a unique idempotency key (`reserve:job:…`,
`spend:job:…`, `refund:job:…`, `earn:task:…`). That makes it impossible to pay a job twice or to
both pay and refund it. `CHECK (… >= 0)` constraints keep balances from going negative, and no
endpoint lets users write balances.

- **Borrow job:** every task, including later phases, is priced at the submitter's maximum rate
  and that total is reserved. A task's real price is units × the service's market rate × the
  assigned machine's multiplier (0 on a machine the borrower has rented). On verified completion
  the sum of real prices is spent and paid to the lenders, and the rest is refunded.
- **Platform job:** each verified task earns the machine owner `PLATFORM_REWARD_PER_TASK`, up to
  `PLATFORM_DAILY_EARN_CAP` credits per owner in any rolling 24 hours, across all their machines.
  At the cap, idle machines get no contribution tasks and a task already running pays only what is
  left. Credits from borrowers' jobs and rentals are not capped: they are paid by other members, not
  created by the platform.
- **Rental:** the booked hours are reserved; at the end the minutes used are spent and paid to the
  owner, and the rest refunded (`reserve/spend/earn/refund:rental:…` keys).
- On a verification failure, exhausted retries or cancellation, the job is refunded instead.

#### Device tiers

`services/pricing.py` rates each machine from the hardware its worker reports: points for CPU
threads (4 / 8 / 16+ → 1 / 2 / 3), RAM (8 / 16 / 32 GB+ → 1 / 2 / 3) and an NVIDIA GPU (2). The
tier caps the listing:

| Tier | Points | Max price | Max hourly rental |
|---|---|---|---|
| Basic | 0–1 | 1.0× | 60 credits |
| Standard | 2–3 | 1.5× | 150 credits |
| Performance | 4–5 | 2.25× | 400 credits |
| High-end | 6+ | 3.0× | 1,000 credits |

The API rejects a listing above the tier's caps. When the worker reports weaker hardware than
before, the listing is lowered to the new caps and the owner is notified. A machine that has
never connected counts as Basic. The tier is shown in the marketplace and the listing editor.

**Verification and reputation.** Each service verifies differently (see [Services](#services)).
Outputs that fail are not paid and count against the machine's reputation score (0–100, shown in the
marketplace); verified work raises it.

#### 3. Worker agent (`worker/`)

Runs on each member's computer and turns it into a compute node.

| File | Purpose |
|---|---|
| `main.py` | Command-line entry point (`--key`, `--api-url`, CPU and RAM limits) |
| `agent.py` | Startup: hardware detection, connection retries, clean shutdown |
| `communication.py` | REST connect/disconnect, 5-second heartbeats, receiving tasks, downloading inputs and uploading outputs |
| `hardware.py` | Hardware snapshot, capability detection and resource-limit checks |
| `executor.py` | The built-in maths workloads |
| `runners.py` | Image batches, video, Blender, transcription and ML training |
| `sandbox.py` | Runs FFmpeg and Blender, in the `lendr/runner` container when Docker is available |
| `runner/Dockerfile` | The runner image: Debian with FFmpeg and Blender |

**Worker protocol**

1. `POST /api/v1/workers/connect` with `X-Worker-Key: <machine id>.<secret>` and the hardware
   snapshot. This alone does not make the machine online.
2. Open `/ws/worker` and send `{"type":"auth","key":…}` as the first message.
3. The server marks the machine online and pushes `config` (sharing on/off and resource limits).
4. The worker sends a `heartbeat` every 5 s.
5. For each `task_assign`, the worker sends either `task_reject` (over its limits) or
   `task_started`, followed by `task_result` or `task_error`. A file-based task also carries signed
   download paths for its inputs and an upload token; the worker uploads each output to
   `POST /api/v1/files?token=…` and lists the returned asset ids in its result.

The connect request reports the machine's **capabilities** (`numpy`, `pillow`, `ffmpeg`,
`blender`, `whisper`, `gpu`, `docker`), and the scheduler only sends tasks the machine can run.

#### 4. Data model (PostgreSQL)

| Table | Contents |
|---|---|
| `users` | Full name, email, bcrypt `password_hash`, `borrow_unlocked_at` (set once, never cleared) |
| `credit_accounts` | One row per user: `available`, `reserved`, `lifetime_earned`, `lifetime_spent` |
| `credit_transactions` | The append-only ledger: type, amount, balances after the movement, unique `idempotency_key` |
| `nodes` | Machines: owner, name, reported hardware, `capabilities`, `status`, `is_lending`, listing (`rate_multiplier`, `hourly_rate`, `visibility`, `circle_id`, `accepted_workloads`), reputation counters, HMAC hash of the connect key |
| `jobs` | `workload_type`, `title`, input `asset_id`, `unit_price`, `max_rate`, `speed`, `circle_id`, `phase`, private `state`, `credit_cost` (reserved), `credit_spent`, timings, result |
| `tasks` | The chunks of a job: `phase`, `units`, `price`, `requires`, per-task timeout, excluded owner, assigned node, status, input/output, retries |
| `assets` | Stored files: owner, job, task, kind (input, output, internal, result, preview), name, size, SHA-256 |
| `rentals` | Machine, renter, owner, hours, hourly rate, reserved and charged credits, status, start and end |
| `circles`, `circle_members` | Friend circles with an invite code, and their members |
| `notifications`, `user_settings`, `lendr_schema` | Notifications, per-user resource limits, schema version |

### Security

- Workers run only LendR's built-in workloads; tasks carry parameters, never commands or code.
  Blender runs with scripts in the scene disabled, and Blender and FFmpeg run in the runner
  container (no network, read-only filesystem, all capabilities dropped, process limit, only the
  task's folder mounted) when Docker is available. Natively, Blender is offered only if the owner
  opts in (`LENDR_ALLOW_NATIVE_BLENDER`).
- Files move through HMAC-signed URLs that expire; a worker can only upload outputs for a task that
  is currently assigned to its machine, and only those files count as the task's output.
- ML validation data never leaves the coordinator, so lenders can't tune results to it.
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

The stack (`docker-compose.yml`) runs four services, plus an optional worker:

| Container | Image | Role | Networks |
|---|---|---|---|
| `lendr-web` | `lendr/web:local` (nginx) | Dashboard, worker download, proxy to the API (port 3000) | edge |
| `lendr-api` | `lendr/api:local` | FastAPI coordinator: REST, WebSockets, scheduler, ledger (port 8000) | edge, data |
| `lendr-postgres` | `postgres:16-alpine` | Database and task queue | data |
| `lendr-redis` | `redis:7-alpine` | Rate-limit counters | data |
| `worker` (profile `worker`) | `lendr/worker:local` | A compute node inside Docker | edge |

The `lendr-data` network is internal, so PostgreSQL and Redis have no published ports and no
internet access; only the API reaches them. Every service has a health check, restarts unless
stopped, runs with `no-new-privileges`, and rotates its logs (3 × 10 MB). Data lives in the
`lendr-postgres-data`, `lendr-redis-data` and `lendr-api-storage` volumes.

```bash
docker compose ps                   # status and health
docker compose logs -f api          # follow one service
docker compose build --no-cache     # rebuild every image from scratch
```

### Connecting a machine

Go to **My Machines → Add machine** and copy the connect key. The key is only shown once; you can
generate a new one from the machine's page later.

Run a worker inside Docker, either once:

```bash
docker compose run --rm -e LENDR_CONNECT_KEY=<key> worker
```

or as a service, with `LENDR_CONNECT_KEY=<key>` in `.env`:

```bash
docker compose --profile worker up -d
```

Or run it directly on any computer with Python 3.11 or newer. This shares that computer's real
hardware, whereas a worker inside Docker reports the Docker VM's CPU and memory.

```bash
cd worker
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
| `PLATFORM_DAILY_EARN_CAP` | `1000` | Most contribution credits one member can earn in any 24 hours (`0` = no cap) |
| `BORROW_CREDITS_PER_TASK` | `10` | Price per task when borrowing; paid to the lending machine's owner |
| `PLATFORM_TASKS_ENABLED` | `true` | Send idle sharing machines contribution tasks so members can earn their first credits |
| `PLATFORM_TASK_INTERVAL_SECONDS` | `5` | Minimum gap between contribution tasks for one machine |
| `API_PORT`, `WEB_PORT` | `8000`, `3000` | Ports published by Docker Compose |
| `LENDR_CONNECT_KEY` | empty | Connect key for the Compose `worker` service |
| `STORAGE_DIR` | `./data/storage` | Where job files are stored (`/data/storage`, a volume, in Docker) |
| `MAX_UPLOAD_MB` | `2048` | Largest input file a member can upload |
| `MAX_RENTAL_HOURS` | `72` | Longest rental that can be booked |
| `LENDR_SANDBOX` (worker) | `auto` | `auto`: use the runner container when available; `docker`: require it; `native`: never use Docker |
| `LENDR_ALLOW_NATIVE_BLENDER` (worker) | `false` | Offer Blender rendering without the container |

## Development and tests

Run PostgreSQL and Redis in Docker and the rest directly on your machine. Stop the full Docker stack
first (`docker compose down`), because both use the same container names. Then, from the repository
root:

```bash
docker compose -f deploy/docker-compose.dev.yml up -d
```

Run each of these in its own terminal, starting from the repository root each time:

```bash
# API on http://localhost:8000
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --port 8000
```

```bash
# Dashboard on http://localhost:5173
cd frontend
npm install
npm run dev
```

```bash
# Worker
cd worker
pip install -r requirements.txt
python main.py --key <key> --api-url http://localhost:8000
```

Use a separate virtual environment for `backend` and `worker`. The Vite dev server proxies `/api` and
`/ws` to the API; the worker connects to the API directly on port 8000.

To let a machine run Blender (and FFmpeg) in the sandbox, build the runner image on it once:

```bash
docker build -t lendr/runner:latest worker/runner
```

Transcription needs `pip install faster-whisper` on the lending machine.

Run the tests from the repository root, with each Python service's dependencies installed:

```bash
(cd backend && python -m pytest -q)          # API, including end-to-end tests with real workers
(cd worker && python -m pytest -q)           # worker
(cd frontend && npm test && npm run build)   # dashboard
```

The API tests use SQLite by default. The concurrency tests need PostgreSQL and are skipped
otherwise. To run them, start a throwaway database (it is wiped before every test):

```bash
docker run -d --name lendr-testdb -p 15432:5432 \
  -e POSTGRES_USER=lendr -e POSTGRES_PASSWORD=test -e POSTGRES_DB=lendr_test postgres:16-alpine
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://lendr:test@localhost:15432/lendr_test python -m pytest -q
```

### Project layout

```
LendR/
├── frontend/                 React, TypeScript, Vite and Tailwind dashboard
│   └── src/                  Pages, components, hooks and API client
├── backend/                  FastAPI coordinator
│   ├── app/                  REST API, WebSockets, scheduler, workloads, ledger, storage
│   └── tests/
├── worker/                   Python worker that runs on members' computers
│   ├── runner/               Sandbox image for Blender and FFmpeg
│   └── tests/
├── deploy/
│   ├── Caddyfile             Caddy configuration for production
│   └── docker-compose.dev.yml   PostgreSQL and Redis for local development
├── docs/                     Technical overview
├── docker-compose.yml        Full local stack
└── docker-compose.prod.yml   Production stack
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
- **Contribution rewards are capped per account, not per person.** The daily cap stops one
  account farming credits, but nothing stops someone opening several accounts.
- **Device tiers trust the worker's report.** Hardware is self-reported, so a modified worker
  could claim a higher tier. A benchmark task would be needed to confirm it.
- **GPU use is limited.** Blender (Cycles) and Whisper use an NVIDIA GPU when present; video
  encoding and ML training run on the CPU. AMD and Apple GPUs aren't used in the container.
- **Verification is sampled**, not exhaustive, for Blender, transcription and the maths spot checks;
  video encoding checks lengths but not picture quality.
- **Local file storage.** Files live on the API server's disk (one instance). An S3/MinIO backend and
  automatic clean-up of old job files aren't implemented yet.
- **Untested here:** Blender rendering and Whisper transcription. Their coordinator logic is
  tested with simulated outputs, but the runner image and those tools weren't run end to end.
- **Uploads pass through the API** and nginx, so very large files depend on the server's upload speed.
- **Logout is client-side.** JWTs aren't revoked on the server, and there is no email verification
  or password reset.
- **Platform job rows accumulate**; there's no cleanup job yet.
- **Desktop app** (a Tauri shell around the dashboard and worker) is planned but not started.
