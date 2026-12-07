# Phase 1 Checklist

## Built and verified
- [x] Monorepo scaffold, Docker Compose (API, web, market, PostgreSQL, Redis, NATS)
- [x] FastAPI application, health endpoints (`/health/ready` checks Postgres and Redis)
- [x] Argon2id passwords; first-run administrator setup; registration closed afterwards
- [x] Login throttling (per client behind the HTTPS proxy, per account otherwise)
- [x] **Server-side sessions**: sign-out revokes the token on the server; sign out of all devices;
      12 h absolute session lifetime; short-lived access token refreshed in the background
- [x] **Two-factor authentication** (TOTP authenticator app): encrypted secret, replay protection,
      8 one-time recovery codes, password + code required to disable
- [x] Change password (signs out every other device)
- [x] Next.js dashboard: sign-in, live prices panel, Security page; API/market never exposed to the browser
- [x] Demo-safe defaults; the API refuses to start with `LIVE_TRADING_ENABLED=true` or a weak `JWT_SECRET`
- [x] Database migrations 0001-0003 verified up/down/up on Postgres 16
- [x] Automated tests (32 API, 15 market) + GitHub Actions CI; browser end-to-end run of setup, MFA,
      sliding session, revocation and recovery codes against the real container stack
- [x] Non-root containers, committed lockfile, `.env` git-ignored
- [x] `scripts/verify-phase1.sh` acceptance check
- [x] Stack booted on the target Ubuntu VM (ports remapped to avoid other projects)

## Acceptance
- [x] `./scripts/verify-phase1.sh` on the target Ubuntu VM: **19 passed, 0 failed** (3 warnings, accepted below)

## Phase 1 declared complete by the owner with these accepted risks
- Two-factor authentication is available (Security page) but was not confirmed enabled on the owner's account.
- Host firewall (UFW) state was not confirmed.
- The dashboard is served over plain HTTP on a trusted LAN address; HTTPS needs a domain (`docs/SETUP.md` section 3).
  Do not use it from outside the trusted network until HTTPS and two-factor are in place.

Nothing in Phase 1 can place an order. Next: demo-account connection (read-only first), see `docs/FAST_EXECUTION_ROADMAP.md`.
