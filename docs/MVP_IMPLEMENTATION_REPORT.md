# LendR MVP — implementation report

_Date: 2026-12-01 · Branch `feat/mvp-marketplace` (from `improve-auth-errors-dev-cors`)._

## Summary

LendR now works end to end as a peer-to-peer computing marketplace:

1. User A registers a machine. A worker connects it with a one-time key, and it turns **online** only
   when the live connection and heartbeats exist.
2. A turns on **sharing**, and the machine appears in User B's **Compute Marketplace** (anonymised).
3. A's machine runs verified computational tasks and A **earns credits**, recorded in a ledger.
4. At **1,000 lifetime credits**, borrowing unlocks permanently. This is enforced by the backend.
5. A submits a job, which runs on **B's** machine (never A's own). Credits are reserved, then paid to B
   when the result is verified, or refunded if the job fails.

The existing architecture was kept: FastAPI coordinator, in-process scheduler, WebSocket workers and the
allowlisted workloads with their verification. What changed is listed below.

## What was audited (phase 1)

`docs/TECHNICAL_AUDIT.md` (from the previous session) already listed the main problems. These were fixed
in this work:

| Problem | Fix |
|---|---|
| Balance recomputed from a full ledger scan; no account row; `max(0, …)` hid inconsistencies | `credit_accounts` table with DB `CHECK (>= 0)` constraints. All movements go through `services/credits.py` |
| Cancel could race settlement (a job could be both refunded and paid) | Cancel runs through the scheduler's per-job lock plus a job row lock; idempotency keys `reserve/spend/refund:job:<id>` |
| A machine showed **online** as soon as it registered | Machines start offline. Only the authenticated worker WebSocket makes them online |
| `GET /nodes` exposed every node with owner ids | Removed. The marketplace returns only connected and sharing machines, with anonymised ids |
| The "marketplace" listed workload types, not machines | New machine marketplace with filters and a details page |
| Worker logged in with the account email and password (with demo defaults in scripts) | Per-machine **connect keys** (HMAC-hashed, rotatable). The key is sent in the first WebSocket message, not the URL |
| Prices in the catalogue did not match the real charge | One configurable price per task; the UI shows the real cost |
| No Dockerfiles; compose ran only Postgres and Redis | Dockerfiles for api, web (nginx) and worker; root `docker-compose.yml` with health checks |
| Dev secrets were only warned about in production | The API refuses to start with dev secrets unless `APP_ENV=development` |

## What was built

### Backend (`services/api`)
- **Auth**: register (full name, email, password, confirm password, strength check), login, profile,
  profile update, password change. bcrypt + JWT. Validation errors come back as readable messages.
- **Users** have a full name, email, credit account, `borrow_unlocked_at` (persistent unlock) and a
  registration date. New users start with **0 credits**.
- **Machines**: register, list, detail (with recent tasks and credits earned per machine), start/stop
  sharing, rotate key, remove (blocked while a task runs).
- **Workers**: `POST /workers/connect` (hardware report), WebSocket auth handshake, 5 s heartbeats,
  `task_started` progress, results/errors/declines, graceful disconnect. A machine is marked offline
  within 20 s of losing heartbeats or its socket, and its tasks are requeued.
- **Marketplace**: connected and sharing machines only, with filters (threads, RAM, GPU, idle now), a
  details page and the workload catalogue with prices.
- **Credits**: summary, paginated and filterable ledger (with the balance after each row), daily series.
  There is no endpoint that writes balances.
- **Jobs**: submit (checks unlock and balance, reserves credits atomically), optional target machine,
  list/filter, detail with tasks and verified result, cancel with refund.
- **Network stats and notifications** (unlock, job completed/failed, first machine connection).
- **Contribution tasks**: idle sharing machines receive platform-funded sum-of-squares tasks (exactly
  verifiable). This is how new users earn their first credits.
- **Redis** is used for rate limiting shared across API processes, with an in-process fallback.
  PostgreSQL remains the queue and source of truth.

### Worker (`services/worker-agent`)
`python main.py --key <connect key> [--api-url …]`. It reports real hardware (psutil), keeps a
reconnecting outbound WebSocket, declines tasks above the owner's CPU/RAM limits, and runs only the
three allowlisted workloads in a temporary directory.

### Frontend (`apps/web`)
Redesigned to the requested dark palette and Inter typography. The sidebar has Overview, My Machines,
Compute Marketplace, My Jobs, Credits and Settings. The top bar shows the page title, live network
status, notifications and a profile menu. Pages:

- **Auth**: the concept in three steps, plus the registration and sign-in forms.
- **Overview**: credit balance, contribution journey, my computers, network activity, recent jobs, a
  14-day credits chart (shown only when there is data).
- **My Machines**: onboarding steps, add-machine dialog with key and commands, cards with live
  CPU/RAM and badges (ONLINE / OFFLINE / SHARING / NOT SHARING / BUSY / waiting for worker).
- **Machine detail**: specs, live resources, tasks run, credits earned, rotate key, remove (each with a
  confirmation dialog).
- **Compute Marketplace**: filters, live table, machine details page with "Borrow this machine".
- **My Jobs**: submit form (or a locked state showing progress), status tabs, job detail with tasks,
  verified result, cost and cancel.
- **Credits**: balances and a ledger table (date, description, type, earned, spent, job, balance after)
  with filters and pagination.
- **Settings**: profile (id, registration date, unlock status), resource limits, password.

All data comes from the API. There are loading, error and empty states, toasts, form validation, a
toast when borrowing unlocks, and live refresh over WebSocket (throttled) with a 10 s fallback poll. The
layout is responsive, checked at 375 px wide with no horizontal page scroll.

### Docker
`docker compose up --build` starts postgres, redis, api, web and worker, with health checks,
`depends_on: service_healthy`, named volumes and nginx proxying `/api`, `/ws` and `/health`. The worker
service waits for `LENDR_CONNECT_KEY`.

## What was tested

| Suite | Result |
|---|---|
| API on **PostgreSQL** (`TEST_DATABASE_URL=…`) | **40 passed**: ledger invariants (7), HTTP/auth/limits/validation (12), health (2), end-to-end journey (1), concurrency attacks (18) |
| API on SQLite (default) | **22 passed**, 18 skipped (the concurrency tests need PostgreSQL row locks) |
| Worker (`pytest`) | **4 passed** |
| Web (`vitest`) | **6 passed**; `tsc` clean; production build OK |
| Journey test stability | 10/10 consecutive passes after fixing the two races below |

**Concurrency tests** (`tests/test_concurrency.py`, PostgreSQL only) open many database sessions at
once, bypassing the app's in-process locks:

- 12 parallel reservations against 100 credits: exactly 2 succeed and the balance never goes negative.
- 10 parallel settlements with the same idempotency key: applied exactly once.
- 16 rounds of cancel racing job completion, driven by **two separate schedulers** (as two API
  processes would be), with staggered timing. Both outcomes occurred (10 cancels, 6 completions), and
  every round ended with either reserve + spend or reserve + refund, never both, and nothing left
  reserved.

**Failure recovery against the Docker stack** (a live worker earning credits throughout):

| Scenario | Result |
|---|---|
| API container restarted | Worker reconnected in ~3 s and resumed earning |
| PostgreSQL restarted | API answered again in ~1 s (a clean 503 "try again" during the outage, no crash); earning resumed |
| Redis restarted | No user-visible effect (in-process rate-limit fallback) |
| Worker hard-killed | Shown offline at once, removed from the marketplace, its task requeued |
| Worker frozen (silent network loss) | Marked offline after 19 s (heartbeat timeout 20 s), task requeued; came back online 2 s after unfreezing |
| Ledger after all of the above | `available = earned − spent − reserved` held |

**Dashboard click-through**: every page, machine and job details, the notifications panel, the
add-machine dialog and the 404 page, with no runtime errors and every request returning 200.

**`tests/test_journey.py`** runs a real uvicorn server with real worker agents over WebSockets and covers
all seven acceptance tests:

1. Register and authenticate A and B.
2. A registers a machine; it is offline until the worker connects, then online but not sharing (not
   listed); then sharing.
3. B sees A's machine with correct hardware and no owner, name or email in the payload. A does not
   see its own machine.
4. A earns credits from verified tasks; ledger rows show machine and description; per-machine stats
   update; unlock notification.
5. Unlock at 1,000 credits; B still gets 403.
6. A borrows, and the job runs only on B's machine. The result is mathematically correct. Ledger shows
   reserve + spend; B earns exactly the cost. A targeted borrow works; borrowing your own machine is
   rejected.
7. A failing worker fails the job: exactly one refund, the lender earns nothing, re-cancelling returns
   409 with no second refund. Cancelling a queued job refunds once. When workers stop, machines drop out
   of the marketplace. Unlock persists.

**Against the running Docker stack** (through nginx on :3000, with workers as containers): offline →
online → sharing → listed for the other user → 50-credit verified earnings → B blocked from borrowing.
In the browser: sign-in, overview, machines, marketplace, credits, unlock state, and borrowing a specific
marketplace machine from the UI (4/4 tasks verified, 40 credits paid to the lender). Mobile layout was
checked as well.

**Bugs found and fixed during verification**

- The stale-machine sweep used a connection snapshot taken before reading the DB. A worker connecting
  mid-sweep was marked offline and its socket dropped, so it never appeared in the marketplace.
- Lost update: turning on sharing while a worker was connecting could leave status `paused` with sharing
  on. Heartbeats now reconcile the status.
- The ledger linked to other users' or platform jobs, which 404ed. Only your own jobs are linked now.
- Mobile grid overflow on long CPU names.

**Found and fixed in the reliability pass**

- **Session tokens in logs**: the dashboard's live-update connection put the login token in the URL,
  so it was written to the API logs. It is now sent in the first WebSocket message, as workers do.
- **No brute-force protection**: login is now limited to 10 failed attempts per account per 15 minutes
  (and 60 attempts per address); registration to 10 per address per hour. Counters are shared through
  Redis, with an in-process fallback.
- **Memory leak**: the scheduler kept one lock per job forever, and contribution tasks create a job
  every few seconds per machine. Finished jobs' locks are now dropped.
- **Scheduler stall**: closing an unresponsive worker's socket blocked the scheduler until the peer
  answered, delaying task requeueing. Sockets are now closed in the background.
- **Crash on early disconnect**: a dashboard or worker disconnecting before authenticating (e.g.
  during a server restart) raised an unhandled exception. It is now handled.
- **Raw 500s during database outages**: these now return 503 with a "try again" message. Any other
  unexpected error returns a readable JSON message and is logged.
- **Removing a machine with queued jobs targeted at it**: those jobs could silently run elsewhere.
  They are now cancelled and refunded, with the reason shown on the job.

## What remains incomplete or simplified

- **Contribution tasks are platform-funded.** Credits for them are created by the platform, not paid by
  another user. This bootstraps the economy (otherwise nobody could ever reach 1,000), but there is no cap
  or anti-farming limit. The rate is configurable (`PLATFORM_REWARD_PER_TASK`,
  `PLATFORM_TASK_INTERVAL_SECONDS`, `PLATFORM_TASKS_ENABLED`).
- **Execution is real but limited**: three predefined CPU workloads. GPUs are detected and shown for
  discovery only; no task uses them. "Available threads" is an estimate from CPU usage.
- **Verification**: sum of squares is checked exactly; benchmark and vector jobs are spot-checked (one
  random chunk). A dishonest worker is caught with probability ≥ 1/chunks per job. There is no
  reputation system.
- **Single API instance**: the scheduler and WebSocket hub are in-process. Ledger correctness under
  multiple instances is covered by row locks and unique keys, but task dispatch and live events assume
  one API process.
- **No migrations**: schema changes recreate the database **in development only**
  (`DB_RESET_ON_SCHEMA_CHANGE`). The first time the new API starts against the old local
  `lendr-postgres` container, its old data is dropped. Other environments refuse to start on a schema
  mismatch.
- **Platform jobs accumulate** (one row per contribution task). There is no cleanup job yet.
- **Logout is client-side** (JWTs are not revoked server-side). There is no email verification or
  password reset.
- **Docker workers** report the Docker VM's hardware; run the worker natively to share a physical machine.
- The web bundle is ~730 kB (mostly Recharts); code-splitting is not done.
- PostgreSQL tests are opt-in (they need a throwaway database; see the README). The default `pytest`
  run uses SQLite and skips the concurrency tests.
- Changing your password does not sign out other sessions (tokens stay valid for up to 24 hours).
- The dashboard refreshes all data on every change event (throttled to once per 2.5 s) and polls every
  10 s, so it is chattier than it needs to be with many users.
