# LendR — Technical Audit

_Audit date: 2026-12-01 · Baseline commit `f7a4355` · Baseline test run: API 14 passed, worker 4 passed, web 2 passed._

This document records the state of the repository **before** the LendR 2.0 repair work. Each finding lists severity, location and the fix applied (see `docs/MVP_IMPLEMENTATION_REPORT.md` for what was fixed and verified).

Severity: **P0** = money/correctness, **P1** = reliability/security, **P2** = usability, **P3** = polish.

---

## 1. Architecture snapshot

| Component | Tech | Notes |
|---|---|---|
| `services/api` | FastAPI 0.115, SQLAlchemy 2 async, asyncpg, Redis | Single process; scheduler runs in-process on startup |
| `services/api/app/scheduler/dispatcher.py` | Postgres-as-queue + in-memory WS hub | Per-job asyncio locks + `SELECT … FOR UPDATE` |
| `services/worker-agent` | Python, psutil, websockets | Logs in with user email/password, registers node, WS loop |
| `apps/web` | React 18, Vite, Tailwind, zustand | No router; navigation via store state |
| `infrastructure/docker-compose.yml` | postgres:16, redis:7 | No app services |
| `apps/desktop` | placeholder | Not in scope |

Schema is created by `Base.metadata.create_all` at startup. There is no migration tooling.

---

## 2. Credit system (P0)

The credit unit is the integer **LendR Point (LP)**. Balance was derived on every request by summing `points_transactions` rows (`reward`, `reserve`, `release`, `spend`).

| # | Finding | Severity | Location |
|---|---|---|---|
| C1 | **No account table.** Balance recomputed by an O(n) scan of the user's full history on every call; no `reserved`, `lifetime_spent` or `total_refunded` stored. | P0 | `services/points_service.py::compute_points_summary` |
| C2 | **No balance snapshots on ledger rows.** Rows lack `balance_before` / `balance_after` / `status`, so the ledger cannot be audited row by row. | P0 | `models/points.py` |
| C3 | **Cancel races settlement.** `POST /jobs/{id}/cancel` did not take the scheduler's per-job lock or a row lock. A job completing at the same moment could run both `release` (cancel) and `spend` (settle), or `release` twice under different code paths. Idempotency keys prevented an exact duplicate row, but `release` + `spend` together over-credit the borrower. | P0 | `routes/jobs.py::cancel_job`, `dispatcher._settle_job` |
| C4 | **Silent no-op on invalid amounts.** `record_transaction_idempotent` returned `(None, False)` for `amount <= 0` instead of raising; callers treated this as "duplicate". | P0 | `points_service.py` |
| C5 | **`max(0, …)` masked negative balances.** A ledger inconsistency would show as 0 instead of failing loudly. | P0 | `points_service.py` |
| C6 | **No initial allocation.** New users started at 0 and could only borrow after earning 1,000 LP; no ledger row documents the starting state. | P1 | `routes/auth.py` |
| C7 | **No platform fee / settlement identity.** There was no record proving `charge = provider rewards + platform fee`. | P1 | `dispatcher._settle_job` |
| C8 | **No refund totals or explicit refund types.** Failed and cancelled jobs both used generic `release`, so they could not be told apart in the history. | P1 | dispatcher, jobs route |
| C9 | **Platform-funded rewards minted from nothing.** `platform_earn` / `demo_borrow` rewards had no counter-entry. Kept as documented behaviour (it is the earn faucet), now typed `provider_reward` with `job_id`, and reported separately. | P2 | dispatcher |
| C10 | **Catalog cost mismatch.** The workload catalog advertised `estimated_lp_cost` 40/30/35 while actual pricing is per-chunk (10/8/9 × chunks). The UI showed the wrong price. | P1 | `services/workloads.py` |
| C11 | **Per-process locks only.** `asyncio.Lock` per user/job does not protect against two API replicas. Row locks (`FOR UPDATE`) cover Postgres. SQLite (tests) has no `FOR UPDATE`. | P1 | jobs route, dispatcher |
| C12 | **History endpoint unpaginated.** Returned every row. | P2 | `routes/points.py` |

## 3. Job lifecycle

| # | Finding | Severity |
|---|---|---|
| J1 | No `name` on jobs. No `actual_cost`, no per-job log/event trail. | P2 |
| J2 | Lifecycle states were `pending/running/completed/failed/cancelled`; spec requires `queued` and `assigned` to be visible. | P2 |
| J3 | Job detail exists only as a modal; no deep link. | P2 |
| J4 | Stranded-job finalisation and timeout sweeps settle through the same `_settle_job`, so they are only correct once C3 is fixed. | P0 |

## 4. Machines / nodes

| # | Finding | Severity |
|---|---|---|
| N1 | `POST /nodes/register` set status `online` before any WS connection or heartbeat existed. The marketplace could show a machine as available that never connected. | P1 |
| N2 | `GET /nodes` returned every node on the network, with owner ids, to any authenticated user. | P1 |
| N3 | No `worker_version` column; no per-machine earnings or completed-task counts. | P2 |
| N4 | The "Marketplace" page listed workloads, not machines. | P2 |

## 5. Security

| # | Finding | Severity |
|---|---|---|
| S1 | Default `jwt_secret_key` / `node_token_pepper` in non-dev environments only logs a warning. | P1 |
| S2 | Worker node token sent in the WS query string (shows up in proxy logs). | P2 |
| S3 | Worker `main.py` ships a default password `LendrDemo123!`. `start-all.bat`, `start-worker.ps1` and `START_COMMANDS.txt` contain hardcoded demo account credentials. | P1 |
| S4 | No roles; no admin boundary. Any "admin adjustment" would have no protection. | P1 |
| S5 | Rate limiting is in-memory per process (acceptable for single-instance dev; documented). | P2 |
| S6 | Password hashing (bcrypt) and HMAC node tokens are correct. CORS limited to configured origins and a localhost regex in dev. | OK |

## 6. Dashboard / data correctness

| # | Finding | Severity |
|---|---|---|
| D1 | `/dashboard/summary` activity series bucketed by `HH:MM` only, so events on different days at the same minute were merged. | P2 |
| D2 | UI labelled several fields `demo_reward_rate_per_task`; copy refers to "demo" mode in production screens. | P3 |

## 7. Mock / fake data

No randomly generated charts were found. The overview chart is driven by real ledger data, but D1 distorts it. The workload catalog costs (C10) are the main misleading figures.

## 8. Deployment blockers

| # | Finding | Severity |
|---|---|---|
| B1 | No Dockerfiles for API, web or worker; compose runs only Postgres and Redis. | P1 |
| B2 | No migrations. Schema changes on an existing DB require `create_all` plus manual `ALTER`. | P1 |
| B3 | `START_COMMANDS.txt` stale and contains credentials. | P2 |

## 9. Frontend

| # | Finding | Severity |
|---|---|---|
| F1 | Palette and typography do not match the spec (dark-first #090D14 base, Inter). | P3 |
| F2 | Sidebar not collapsible; sections differ from spec (no Activity, Documentation, Credits & Billing). | P2 |
| F3 | Points page: no filters, search, pagination, CSV export, or balance-after column. | P2 |
| F4 | Marketplace shows workloads (N4). | P2 |

---

## 10. Implementation plan

1. **Credit ledger rebuild (C1–C8, C12, J4):** add a `credit_accounts` table (available, reserved, lifetime_earned, lifetime_spent, total_refunded), extend the ledger with `balance_before`, `balance_after`, `status` and the new types, and route every movement through one service that locks the account row, validates, writes the ledger row and updates the account in a single transaction. Settlement: `release` unused reservation, `execution_charge`, `provider_reward` per lender, `platform_fee`. Cancel takes the scheduler job lock and the job row lock.
2. **12 credit tests**, plus a ledger-consistency check (`sum(ledger) == account`).
3. **API repairs:** roles plus an admin-only adjustment endpoint, job name, actual cost and events, node `worker_version`, heartbeat-derived status, per-machine earnings, machine marketplace endpoint, paginated and filterable history, CSV export, fixed dashboard buckets, production refusal of dev secrets.
4. **Frontend redesign** to the spec.
5. **Docker** (API, web, worker), README, env docs, credential scrub.
6. **Verification:** pytest (API and worker), vitest, `tsc`, browser preview, compose config.
