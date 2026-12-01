# Deploying LendR for your friends

You will run the whole site on one small Linux server with Docker. Caddy gets a free HTTPS certificate
automatically. Your friends open `https://your-domain`, create accounts, and download the worker from
the site to share their own computers.

```
friends' browsers ──HTTPS──▶ Caddy :443 ──▶ nginx (dashboard, /api, /ws) ──▶ API ──▶ PostgreSQL, Redis
friends' workers  ──HTTPS/WSS──┘                     (all inside one server, only Caddy is public)
```

Expect about 30 minutes the first time and roughly US$5–7 a month.

---

## 1. Get a server

Any VPS provider works: Hetzner, DigitalOcean, Linode, Vultr, AWS Lightsail and so on. Choose:

- **Ubuntu 24.04 LTS**
- **2 GB RAM or more** (1 GB can run out of memory while building the images)
- Add your SSH key while creating it

Note the server's **public IPv4 address**, for example `203.0.113.10`.

## 2. Get a domain name (or use a free one)

**Option A, your own domain.** In your domain registrar's DNS settings, add an **A record**:

| Type | Name | Value |
|---|---|---|
| A | `lendr` (or `@` for the root) | `203.0.113.10` |

Your site will be `lendr.yourdomain.com`. DNS can take a few minutes to update.

**Option B, no domain.** Use the free sslip.io name for your IP, written with dashes:
`203-0-113-10.sslip.io`. It already points at your server and works with HTTPS. Nothing to set up.

## 3. Put the code somewhere the server can fetch it

The project is not on GitHub yet. Pick one:

**Option A, private GitHub repository (recommended, makes updates easy).** Create an empty
**private** repository on github.com, then on your PC:

```powershell
cd C:\Projects\LendR
git add -A
git commit -m "LendR MVP"
git remote add origin https://github.com/<you>/lendr.git
git push -u origin feat/mvp-marketplace
```

**Option B, copy it directly (no GitHub).** On your PC:

```powershell
cd C:\Projects\LendR
git add -A; git commit -m "LendR MVP"
git archive --format=tar.gz -o lendr.tar.gz HEAD
scp lendr.tar.gz root@203.0.113.10:/root/
```

`git archive` contains only committed files, so your local `.env` and secrets are never copied.

## 4. Prepare the server

Connect, install Docker and turn on the firewall:

```bash
ssh root@203.0.113.10

curl -fsSL https://get.docker.com | sh

ufw allow OpenSSH
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
```

Ports 80 and 443 must be open. Port 80 is used to obtain the HTTPS certificate and to redirect to HTTPS.

## 5. Get the code onto the server

```bash
# Option A (GitHub): you will be asked for your GitHub username and a personal access token
git clone -b feat/mvp-marketplace https://github.com/<you>/lendr.git /opt/lendr

# Option B (copied archive)
mkdir -p /opt/lendr && tar -xzf /root/lendr.tar.gz -C /opt/lendr

cd /opt/lendr
```

## 6. Configure secrets

```bash
cp .env.production.example .env
openssl rand -hex 32    # run three times, one value each for the three secrets below
nano .env
```

Fill in:

| Setting | Value |
|---|---|
| `DOMAIN` | `lendr.yourdomain.com` or `203-0-113-10.sslip.io`, with no `https://` |
| `ACME_EMAIL` | your email, for certificate expiry notices |
| `JWT_SECRET_KEY` | a random value from `openssl rand -hex 32` |
| `NODE_TOKEN_PEPPER` | a different random value |
| `POSTGRES_PASSWORD` | a different random value |

Save with Ctrl+O, Enter, then exit with Ctrl+X. If any of these are missing, the stack refuses to start
and names the missing value.

## 7. Start it

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

The first build takes a few minutes. Then check:

```bash
docker compose -f docker-compose.prod.yml ps        # every service "running", the others "healthy"
curl https://$(grep ^DOMAIN= .env | cut -d= -f2)/health
```

Open `https://your-domain` in a browser. You should see the LendR sign-up page with a valid padlock.
If the certificate is not ready yet, wait a minute; Caddy requests it on the first visit.

## 8. Invite your friends

Send them the link. Each friend then:

1. Creates an account.
2. Opens **My Machines → Add machine** and copies the key. The dialog shows the exact commands for
   Windows or macOS/Linux, already filled in with your site address.
3. Installs **Python 3.11+** if they don't have it, then runs those commands on their own computer. The
   worker is downloaded from your site (`/downloads/lendr-worker.zip`), so they don't need the repository.
4. Turns on **Sharing**. They start earning credits and unlock borrowing at 1,000.

Borrowing needs at least two people sharing, because a job never runs on its owner's machine.

To share your own PC as well, do the same: run the worker on your PC with `--api-url https://your-domain`.

---

## Day-to-day operations

All commands run in `/opt/lendr` on the server.

| Task | Command |
|---|---|
| Status | `docker compose -f docker-compose.prod.yml ps` |
| Logs (API) | `docker compose -f docker-compose.prod.yml logs -f api` |
| Restart | `docker compose -f docker-compose.prod.yml restart` |
| Stop | `docker compose -f docker-compose.prod.yml down` (keeps data) |

**Updating to a new version.** Commit and push from your PC, then on the server:

```bash
cd /opt/lendr && git pull
docker compose -f docker-compose.prod.yml up -d --build
```

> **Database changes:** LendR has no migration tool yet. If an update changes the database schema, the
> API refuses to start in production rather than corrupt data. Back up first, then either migrate by
> hand or reset (below).

**Back up the database** (do this before updates, and regularly):

```bash
docker compose -f docker-compose.prod.yml exec -T postgres pg_dump -U lendr lendr | gzip > ~/lendr-$(date +%F).sql.gz
```

Restore into an empty stack:

```bash
gunzip -c ~/lendr-2026-12-01.sql.gz | docker compose -f docker-compose.prod.yml exec -T postgres psql -U lendr lendr
```

**Reset everything** (deletes all accounts and credits):

```bash
docker compose -f docker-compose.prod.yml down -v
docker compose -f docker-compose.prod.yml up -d --build
```

## Troubleshooting

| Symptom | Check |
|---|---|
| Browser shows a certificate error | `DOMAIN` must exactly match the address you open, DNS must point at the server, and ports 80/443 must be open. See `docker compose -f docker-compose.prod.yml logs caddy` |
| Containers keep restarting | `docker compose -f docker-compose.prod.yml logs api`; usually a missing or wrong value in `.env` |
| A friend's machine never shows Online | They must use `--api-url https://your-domain`, the same address as the browser. "Connect key rejected" means a mistyped or regenerated key |
| `pip` not found on Windows | Reinstall Python with "Add python.exe to PATH" ticked, or use `py -m pip …` as shown |

## Security notes

- Only Caddy (ports 80/443) is reachable from the internet. PostgreSQL, Redis and the API are not.
- Anyone who knows the address can create an account. Share the link only with people you trust.
- Workers run only LendR's three built-in maths workloads and never execute code from other users.
- Keep the server updated: `apt update && apt upgrade -y` from time to time.
