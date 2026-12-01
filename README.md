# LendR

LendR is a peer-to-peer marketplace for spare computing power. Members connect their computers,
share idle CPU and memory with the network, and earn credits for the work those machines complete.
Credits can then be spent to run jobs on other members' machines.

New accounts can't borrow straight away. Each member first has to earn 1,000 credits by contributing
compute. After that, borrowing stays unlocked for good, even if the balance is later spent.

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

```
Browser ──HTTP/WebSocket──▶ nginx ──▶ API (FastAPI) ──▶ PostgreSQL
                                        │      ▲         Redis
                            task_assign ▼      │ heartbeats, results
                               Workers on members' computers
```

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
| `API_PORT`, `WEB_PORT` | `8000`, `3000` | Ports published by Docker Compose |
| `LENDR_CONNECT_KEY` | empty | Connect key for the Compose `worker` service |

Contribution tasks are funded by the platform rather than by another member. They exist so that a
new network, where nobody has credits yet, can get started.

## Development

Run PostgreSQL and Redis in Docker and the rest directly on your machine (Windows scripts shown):

```powershell
docker compose -f infrastructure/docker-compose.yml up -d
.\start-backend.ps1                 # API on http://localhost:8000
.\start-frontend.ps1                # Dashboard on http://localhost:5173
.\start-worker.ps1 -Key <key>
```

The Vite dev server proxies `/api` and `/ws` to the API. Workers started with `start-worker.ps1`
connect to the API directly on port 8000.

### Tests

Run these from the repository root, with each Python service's dependencies installed:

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

## Project layout

```
apps/web/               React, TypeScript, Vite and Tailwind dashboard
services/api/           FastAPI coordinator: REST API, WebSockets, scheduler, credit ledger
services/worker-agent/  Python worker that runs on members' computers
deploy/                 Caddy configuration for production
docs/                   Architecture, deployment guide and implementation notes
infrastructure/         PostgreSQL and Redis for local development
```

## Deployment

`docker-compose.prod.yml` runs the full stack on a single server behind Caddy, which obtains HTTPS
certificates automatically. Only ports 80 and 443 are exposed. Step-by-step instructions are in
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Current limitations

LendR is an early version. Before relying on it with real users, be aware that:

- there are no database migrations yet, so schema changes require recreating or manually migrating
  the database;
- the API is designed to run as a single instance;
- contribution-task rewards are not capped;
- GPUs are detected and listed, but all workloads run on the CPU.

More detail is in [docs/MVP_IMPLEMENTATION_REPORT.md](docs/MVP_IMPLEMENTATION_REPORT.md) and
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
