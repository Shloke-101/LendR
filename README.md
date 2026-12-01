# LendR — peer-to-peer computing marketplace

Share your computer's idle CPU and RAM, earn credits, and borrow compute from other members.

**Lend → Earn 1,000 credits → Borrow.** New members can't borrow straight away. They first contribute
compute and earn **1,000 lifetime credits**, which permanently unlocks borrowing (spending the credits
later does not re-lock it). The backend enforces this.

## Quick start (Docker)

```bash
cp .env.example .env        # Windows: Copy-Item .env.example .env
docker compose up --build
```

| Service | URL |
|---|---|
| Dashboard | http://localhost:3000 |
| API (OpenAPI docs at `/docs`) | http://localhost:8000 |

Then:

1. Open the dashboard and **create an account** (User A).
2. **My Machines → Add machine.** Copy the connect key it shows (shown once).
3. Start a worker with that key, either inside Docker:
   ```bash
   docker compose run --rm -e LENDR_CONNECT_KEY=<key> worker
   ```
   or directly on any computer with Python 3.11+:
   ```bash
   cd services/worker-agent && pip install -r requirements.txt
   python main.py --key <key> --api-url http://<lendr-host>:8000
   ```
4. The machine turns **Online**. Switch on **Sharing**. It is now listed in the **Compute Marketplace**
   for other users, and LendR sends it verified contribution tasks. Each one earns 50 credits by default.
5. After 1,000 credits, borrowing unlocks. **My Jobs** (or a machine's page in the marketplace) lets you
   run a job on *another member's* machine. Your own machines never run your borrowed jobs, so you need
   a second user with a sharing machine to see borrowing end to end.

To keep a worker running as part of the stack, put the key in `.env` as `LENDR_CONNECT_KEY` and run
`docker compose up -d worker`. With no key, the worker service prints instructions and exits.

> A worker inside Docker reports the Docker VM's CPU and RAM. Run the worker natively to share a
> physical machine's real hardware.

## Deploy on the internet

To put LendR on a public HTTPS address for friends, use `docker-compose.prod.yml` (Caddy with automatic
Let's Encrypt certificates, nothing else exposed). Step-by-step guide: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).
Members download the worker from the site itself at `/downloads/lendr-worker.zip`.

## How it works

```
 Dashboard (React) ──HTTP/WS──▶ API (FastAPI) ──▶ PostgreSQL (source of truth + job queue)
                                  │   ▲          └▶ Redis (shared rate limiting)
                     task_assign  ▼   │ heartbeats, task_started, results
                               Worker agents (Python, outbound WebSocket)
```

- **Machines** are registered in the dashboard and stay **offline** until a worker authenticates with the
  machine's connect key and keeps a WebSocket open with heartbeats. Status (online / offline / busy,
  sharing / not sharing) comes only from that live connection.
- **Marketplace** lists only machines that are connected **and** sharing, with an anonymised ID
  (`node-1a2b3c`). Owner names, emails and machine names are never exposed.
- **Workers run only allowlisted tasks**: sum of squares (exactly verified), CPU benchmark (SHA-256)
  and batch vector norm (spot-checked). No arbitrary code is ever sent to a worker.
- **Credits** (`services/api/app/services/credits.py`): one account row per user, plus an append-only
  ledger with idempotency keys. Every movement locks the account row (`SELECT … FOR UPDATE`), and
  DB `CHECK` constraints forbid negative balances.
  - *Earn*: a verified task on your machine. Contribution tasks are platform-funded; borrowed tasks are
    paid by the borrower.
  - *Reserve*: on job submission, after checking unlock status and available balance.
  - *Spend*: on verified completion; the lenders receive exactly the amount spent.
  - *Refund*: on failure, failed verification or cancellation. A job can never be both paid and refunded.

## Configuration

All settings are environment variables. See [.env.example](.env.example) for the full list.

| Variable | Default | Meaning |
|---|---|---|
| `JWT_SECRET_KEY`, `NODE_TOKEN_PEPPER` | dev values | **Must** be long random strings unless `APP_ENV=development` (the API refuses to start otherwise) |
| `BORROW_UNLOCK_THRESHOLD` | 1000 | Lifetime credits needed to unlock borrowing |
| `PLATFORM_REWARD_PER_TASK` | 50 | Credits per verified contribution task |
| `BORROW_CREDITS_PER_TASK` | 10 | Price per task when borrowing |
| `PLATFORM_TASKS_ENABLED` | true | Generate contribution tasks for idle sharing machines |
| `API_PORT`, `WEB_PORT` | 8000, 3000 | Published Docker ports |
| `LENDR_CONNECT_KEY` | – | Key for the Docker `worker` service |
| `DB_RESET_ON_SCHEMA_CHANGE` | true | Development only: recreate a database made by an older LendR schema |

## Local development (without Docker for the app)

```powershell
docker compose -f infrastructure/docker-compose.yml up -d   # PostgreSQL + Redis on localhost
.\start-backend.ps1                                          # API on :8000
.\start-frontend.ps1                                         # Dashboard on :5173 (proxies /api to :8000)
.\start-worker.ps1 -Key <connect key>
```

## Tests

The API suite runs on SQLite by default. To also run the concurrency tests on real PostgreSQL, start a
throwaway database (it is wiped before every test, so never point it at real data):

```powershell
docker run -d --name lendr-testdb -e POSTGRES_USER=lendr -e POSTGRES_PASSWORD=test -e POSTGRES_DB=lendr_test -p 55432:5432 postgres:16-alpine
cd services/api; $env:TEST_DATABASE_URL="postgresql+asyncpg://lendr:test@localhost:55432/lendr_test"; .\.venv\Scripts\python.exe -m pytest -q
```

```powershell
cd services/api;          .\.venv\Scripts\python.exe -m pytest -q   # includes a full multi-user journey over real WebSockets
cd services/worker-agent; .\.venv\Scripts\python.exe -m pytest -q
cd apps/web;              npm test; npm run build
```

See [docs/MVP_IMPLEMENTATION_REPORT.md](docs/MVP_IMPLEMENTATION_REPORT.md) for what works, what was
tested and what is still incomplete.
