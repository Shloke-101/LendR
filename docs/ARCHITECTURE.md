# LendR architecture

## Components

| Path | What |
|---|---|
| `services/api` | FastAPI coordinator: REST API, worker + dashboard WebSockets, in-process scheduler, credit ledger |
| `services/worker-agent` | Python agent that connects a machine with its connect key and runs allowlisted tasks |
| `apps/web` | React + Vite + Tailwind dashboard (React Router, Axios, Zustand, Recharts) |
| `docker-compose.yml` | Full stack: postgres, redis, api, web (nginx), worker |
| `infrastructure/docker-compose.yml` | PostgreSQL + Redis only, published on localhost for local development |

## Data model (PostgreSQL)

- `users`: `full_name`, `email`, bcrypt `password_hash`, `borrow_unlocked_at` (set once, never cleared).
- `credit_accounts`: one row per user with `available`, `reserved`, `lifetime_earned` and `lifetime_spent`,
  each under a `CHECK (… >= 0)` constraint.
- `credit_transactions`: append-only ledger. `type ∈ {earn, reserve, spend, refund}`, `amount > 0`,
  balances after the movement, and a unique `idempotency_key`.
- `nodes` (machines): owner, name, reported hardware, `status`, `is_lending` (sharing), HMAC hash of the
  connect key, `first_connected_at`, `last_heartbeat`.
- `jobs`: `execution_mode` is `platform` (contribution task, no submitter) or `borrow` (user job);
  `target_node_id` is optional; `credit_cost`, timings, result.
- `tasks`: the chunks of a job, with their assigned node, status, input/output, retries and timings.
- `notifications`, `user_settings` (resource limits), `lendr_schema` (schema version).

## API (`/api/v1`)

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

## Worker protocol

1. `POST /api/v1/workers/connect` with `X-Worker-Key: <machine id>.<secret>` and the hardware snapshot.
   This does **not** make the machine online.
2. Open `/ws/worker` and send `{"type":"auth","key":…}` as the first message (the key is never put in a URL).
3. The server marks the machine online, then pushes `config` (sharing on/off and resource limits).
4. The worker sends a `heartbeat` every 5 s. Without heartbeats or a live socket, the scheduler marks
   the machine offline within 20 s and requeues its tasks.
5. The server sends `task_assign`. The worker either declines (`task_reject`, over its limits) or sends
   `task_started`, then `task_result` or `task_error`.

## Scheduling and settlement

The scheduler ticks every second, or right away when something changes. Each tick:

- marks stale machines offline, requeues orphaned tasks, applies timeouts and retries;
- assigns pending tasks to connected, sharing machines. Borrowed work goes first. A borrow job never
  runs on the borrower's own machine. Targeted jobs run only on their target;
- gives each idle sharing machine with no queued work a platform-funded contribution task (sum of
  squares, exactly verifiable).

When a job's last task completes, the result is verified, then settled inside a row lock and a
per-job lock:

- **borrow job**: `spend` from the borrower's reservation, then `earn` for each lender (shares sum to
  exactly the cost);
- **platform job**: `earn` of `PLATFORM_REWARD_PER_TASK` per task.

If verification fails, a task exhausts its retries, or the user cancels, the job is refunded instead.
Idempotency keys (`reserve:job:…`, `spend:job:…`, `refund:job:…`, `earn:task:…`) make duplicate
settlement impossible.

## Security notes

- Workers execute only the three allowlisted workloads, with input bounds checked on both sides.
- Connect keys are random 32-byte tokens, stored as HMAC-SHA256 with a server pepper. They can be
  rotated, which disconnects the old worker.
- The marketplace exposes anonymised IDs and hardware only.
- Users cannot change balances: there is no write endpoint for credits.
- Outside `APP_ENV=development` the API refuses to start with the default secrets.
