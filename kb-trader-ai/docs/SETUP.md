# KB Trader AI — Setup Guide

Everything here runs in **demo/paper mode**. Live trading is not implemented, and the API refuses to start if `LIVE_TRADING_ENABLED=true`.

## 1. What you need

| Need | For | Cost / notes |
|---|---|---|
| Ubuntu 22.04/24.04 (or any machine with Docker) | running the stack | 2 vCPU / 4 GB RAM is enough for now |
| Docker Engine + Compose plugin | everything | `curl -fsSL https://get.docker.com \| sh` |
| A domain name (optional until remote access) | HTTPS | two DNS A records: `app.` and `api.` → server IP |

### Accounts and API keys

**Nothing needs a key today.** Auth is local, and the crypto feed uses Binance's *public* market-data stream.

| Later stage | Account | Key rules |
|---|---|---|
| F2 crypto paper/demo orders | Exchange **testnet/demo** account (e.g. Binance Spot Testnet) | Demo keys only. If a key is ever real, disable withdrawals and restrict to your server IP |
| F2/F6 Forex (MT5) | A **demo** account from each broker + a Windows machine/VM running MT5 | Demo credentials stay on the Windows host; the Ubuntu side never stores terminal passwords |
| F7 cloud AI (optional) | An LLM provider API key (e.g. Anthropic) | Only for slow analysis, never in the order path. Local models need no key |

Never paste keys into chat or commit them. They go in `.env` (git-ignored) or, for exchange/broker secrets later, a secrets store.

## 2. Run it locally (any machine with Docker)

```bash
git clone <this repo> && cd <repo>/kb-trader-ai
cp .env.example .env
# put real random values in .env:
sed -i "s|^JWT_SECRET=.*|JWT_SECRET=$(openssl rand -base64 48 | tr -d '/+=\n')|" .env
sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(openssl rand -hex 16)|" .env
chmod 600 .env
docker compose up --build -d
docker compose ps
```

Check each piece:

```bash
curl localhost:8000/health/ready     # API: Postgres + Redis connected
curl localhost:8100/health/ready     # market service: feed, fresh quotes, event bus
curl localhost:8100/quotes           # latest BTC/USDT and ETH/USDT quotes
curl localhost:8100/stats            # counters + receive->cache latency p50/p95/p99
open http://localhost:3000           # sign-in page, then dashboard with live prices
```

Open `http://localhost:3000`. On first run the page asks you to **create the administrator** (the first account becomes admin; afterwards registration is closed). The browser only talks to port 3000; the web app proxies to the API and market service internally, and the price feed requires being signed in. The same thing via `curl`:

```bash
curl -X POST localhost:8000/auth/register -H 'content-type: application/json' \
  -d '{"email":"you@example.com","password":"at-least-12-characters"}'
curl -X POST localhost:8000/auth/login -H 'content-type: application/json' \
  -d '{"email":"you@example.com","password":"at-least-12-characters"}'
```

**If `/health/ready` on :8100 says "feed disconnected":** your host cannot reach Binance (some countries/clouds are blocked, e.g. binance.com from the US). Set `MARKET_WS_URL` in `.env` to a reachable endpoint (e.g. `wss://stream.binance.us:9443/stream`) and `docker compose up -d market`. The service keeps retrying with backoff and always reports not-ready rather than serving stale prices.

Logs: `docker compose logs -f market api`. Stop: `docker compose down` (add `-v` to also delete data).

### Developing without containers
Each app has its own tests that need no running services:
```bash
cd apps/api    && pip install -r requirements.txt -r requirements-dev.txt && pytest
cd apps/market && pip install -r requirements.txt -r requirements-dev.txt && pytest
cd apps/web    && npm ci && npm run build
```

### Account security
Open **Security** on the dashboard to:
- **Turn on two-factor** (recommended): scan the QR code with an authenticator app, enter the 6-digit code, and **save the 8 recovery codes** (shown once; each works one time).
- **Change password** (signs out your other devices) or **sign out of all devices**.

Sessions last at most 12 hours; while the dashboard is open the sign-in is renewed in the background, and an idle browser is signed out after about 20 minutes. Signing out revokes the session on the server.

**Locked out of two-factor** (lost phone *and* recovery codes), on the VM:
```bash
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "update users set mfa_enabled=false, totp_secret_enc=null, recovery_hashes=null where email='\''you@example.com'\'';"'
```
**Forgotten password:** use the reset command from the earlier setup steps (`docker compose exec api python -c ...`; see README "Operations").
**Never change `JWT_SECRET` casually:** it signs everyone out and makes enrolled authenticators undecryptable (so turn off two-factor first, or use the lock-out command above afterwards).

### Verify the install
```bash
./scripts/verify-phase1.sh     # read-only; prints PASS / WARN / FAIL for config, containers, services, exposure
```

### Connect demo accounts
MT5 demo (Windows agent) and the Binance Spot Testnet: see `docs/DEMO_ACCOUNTS.md`. Read-only; no orders.

## 3. Deploy on the Ubuntu server (HTTPS)

1. **Firewall** — expose only SSH and web:
   ```bash
   sudo ufw default deny incoming && sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw enable
   ```
   Docker publishes ports itself and can bypass UFW, which is why the compose file binds app ports to `127.0.0.1` and never publishes Postgres, Redis or NATS. Do not change that.
2. **DNS** — point `app.yourdomain.com` (and `api.yourdomain.com` if you want the raw API reachable) at the server.
3. **Edit** `deploy/Caddyfile` with your two hostnames.
4. **`.env`** — set the public URLs the browser will use:
   ```
   APP_ENV=production              # hides /docs and /openapi.json
   WEB_ORIGIN=https://app.yourdomain.com
   ```
5. **Start**:
   ```bash
   docker compose -f docker-compose.yml -f deploy/docker-compose.prod.yml up -d --build
   ```
   Caddy fetches certificates automatically on first request (ports 80/443 must be reachable).
6. **Keep the market/NATS ports private.** `:8100` has no authentication and is bound to localhost. Reach it over an SSH tunnel (`ssh -L 8100:localhost:8100 server`), not through Caddy.
7. **Backups** — the data you cannot recreate is the `postgres_data` volume: `docker compose exec postgres pg_dump -U kbtrader kbtrader > backup.sql` on a schedule.
8. **MT5 gateway (later)** — keep the Windows host on a VPN/private network, not the open internet.

Status of this production path: the compose override is syntactically validated, but certificate issuance needs your real domain, so it has not been exercised end to end.

**Login throttling:** 5 wrong passwords for an account block further sign-in attempts for it for 15 minutes. Without the Caddy setup the throttle is per account (so anyone who can reach port 3000 can lock the admin out for 15 minutes by guessing wrongly; `docker compose restart api` clears it). Behind Caddy it is per client address.

## 4. Safety defaults you should not weaken
- `TRADING_MODE=demo`, `LIVE_TRADING_ENABLED=false`, `CRYPTO_FUTURES_ENABLED=false`.
- The API refuses weak/placeholder `JWT_SECRET` values.
- Before any live mode: risk authority, reconciliation, idempotent submission, kill switch, audit trail and independent review (see `docs/FAST_EXECUTION_ARCHITECTURE.md` §15).
