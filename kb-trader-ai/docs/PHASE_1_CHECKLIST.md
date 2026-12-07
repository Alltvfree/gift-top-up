# Phase 1 Checklist

- [x] Monorepo scaffold
- [x] Docker Compose for API, web, PostgreSQL and Redis
- [x] FastAPI application and health endpoints
- [x] Initial user model and migration
- [x] Argon2id password hashing foundation
- [x] JWT access-token foundation
- [x] Next.js dashboard shell
- [x] Demo-safe environment defaults
- [x] Implementation specification
- [ ] Set real `.env` secrets on target Ubuntu host
- [ ] Build and boot containers on target host
- [x] Run database migration (verified up/down/up on Postgres 16)
- [x] Verify health endpoints and API auth flow against real Postgres + Redis; web build verified
- [ ] Verify the same on the target Ubuntu host via `docker compose up`
- [ ] Configure HTTPS/reverse proxy and firewall
- [x] Add automated test suite and CI (14 tests; GitHub Actions workflow)
- [ ] Add refresh-token/session revocation and MFA before production use

Phase 1 is built and verified outside Docker (API on Postgres 16 + Redis, Next.js production build). The compose stack itself has not been booted on the target Ubuntu host.
