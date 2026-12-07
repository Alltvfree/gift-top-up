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

## Remaining, and only you can do them
- [ ] Run `./scripts/verify-phase1.sh` on the VM and get 0 FAIL
- [ ] Enable two-factor on your admin account (dashboard -> Security) and store the recovery codes
- [ ] HTTPS + firewall, **required before using this from outside your trusted network**:
      needs a domain name pointing at the VM (see `docs/SETUP.md` section 3). On a trusted home/office
      LAN, plain HTTP on the LAN address is an accepted risk for Phase 1.

Phase 1 is complete when the three items above are ticked. Nothing in Phase 1 can place an order.
