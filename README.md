# LendR — Peer-to-Peer Compute Lending

LendR is built around **LEND → EARN → BORROW**:

- **Lend**: run the worker agent on a machine you own or trust. It connects out to the coordinator and runs small, verifiable math workloads when you allow it to.
- **Earn**: every verified chunk your machine runs earns **LendR Points (LP)**.
- **Borrow**: once you have earned **1,000 lifetime LP**, you can spend LP to run jobs on *other people's* machines. The LP you spend goes to the lenders who did the work.

> **Security scope**: workers only run three allowlisted workloads (`parallel_sum_squares`, `cpu_benchmark`, `batch_numerical`). They never run arbitrary commands or scripts.

## How the credit system works

| Mode (Jobs page) | Cost to you | Lenders are paid | Runs on |
|---|---|---|---|
| Platform Workload (Earn LP) | free | 10 LP per verified chunk, funded by the platform | any lending machine |
| Controlled Demo Borrow | free | 10 LP per verified chunk, funded by the platform | any lending machine |
| Peer Borrow (needs 1,000 lifetime LP) | 10 / 8 / 9 LP per chunk | exactly what you paid, split across the chunks they ran | other users' machines only |

- Peer-borrow LP is **reserved** when you submit, **paid to lenders** once the result is verified, and **refunded** if the job fails or you cancel it.
- Results are checked before anyone is paid. Sum-of-squares is checked exactly; the other two workloads are spot-checked by recomputing a random chunk.
- If a worker is over its CPU/RAM limits it **declines** the task. The task goes to another machine and no retry is used up.
- CPU/RAM limits come from the dashboard **Settings** page and are pushed to your workers live. Passing `-MaxCpu` / `-MaxRam` to the worker overrides them.

## Prerequisites

- Docker Desktop (PostgreSQL 16 + Redis 7)
- Python 3.11+
- Node.js 20+

## Quick start (Windows)

```powershell
Copy-Item .env.example .env   # first time only, then set real secrets
.\start-all.bat
```

This starts Docker, the API (`http://localhost:8000`), the dashboard (`http://localhost:5173`) and two lender workers under two accounts (`provider1@lendr.dev`, `provider2@lendr.dev`).

Or start each piece yourself:

```powershell
docker compose -f infrastructure/docker-compose.yml up -d
.\start-backend.ps1
.\start-frontend.ps1
.\start-worker.ps1 -Email "you@example.com" -Password "<your password>" -WorkerName "my-laptop"
```

To lend from another computer, point the worker at the coordinator's address:

```powershell
.\start-worker.ps1 -Email "you@example.com" -Password "<your password>" -WorkerName "desk-pc" -ApiUrl "http://<coordinator-ip>:8000" -WsUrl "ws://<coordinator-ip>:8000"
```

## Trying the full loop

1. Sign in at `http://localhost:5173` and start a worker for your account.
2. **Jobs → Platform Workload**: submit jobs. Each verified chunk your machine runs earns you 10 LP. A 64-chunk job earns 640 LP.
3. Once you reach 1,000 lifetime LP, **Peer Borrow** unlocks. Submit a job. It runs only on other users' lending machines, and they receive the LP you spend.
4. Watch the balances and ledger on **Points** and **Overview**.

## Tests

```powershell
cd services/api; .\.venv\Scripts\python.exe -m pytest -q
```

```powershell
cd services/worker-agent; .\.venv\Scripts\python.exe -m pytest -q
```

```powershell
cd apps/web; npm test; npm run build
```

## Configuration

Everything is in `.env` (see `.env.example`). Important settings:

- `JWT_SECRET_KEY`, `NODE_TOKEN_PEPPER`: must be long random values outside local development.
- `DEMO_LP_REWARD_PER_TASK`, `BORROW_UNLOCK_THRESHOLD_LP`: credit economy.
- `TASK_TIMEOUT_SECONDS` (120), `MAX_TASK_RETRIES` (3), `MAX_CONCURRENT_TASKS_PER_NODE` (1), `NODE_REJECT_COOLDOWN_SECONDS` (15): scheduler tuning.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Development status](docs/DEVELOPMENT_STATUS.md)
