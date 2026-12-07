# KB Trader AI

Self-hosted multi-market AI trading platform. Phase 1 is infrastructure only.
**Default mode: demo/paper. Live execution is not implemented or enabled.**

## Confirmed product configuration
- Markets: Forex (multiple MT5 brokers) and crypto (spot + futures)
- AI: hybrid local + cloud providers
- Main host: Ubuntu + Docker Compose
- Forex execution: separate Windows MT5 gateway agents, one configuration per broker/account
- Initial mode: MT5 demo and crypto paper/demo

## Phase 1 stack
- Next.js + TypeScript dashboard
- FastAPI backend
- PostgreSQL (source of truth)
- Redis (cache/queues foundation)
- NATS JetStream (durable market-event bus) and a market-data service (Binance public quotes)
- Docker Compose
- Alembic migrations
- Argon2id password hashing and JWT access tokens

**Full setup guide (local, Ubuntu + HTTPS, accounts/keys): `docs/SETUP.md`.**

## Quick start
1. Copy `.env.example` to `.env`.
2. Replace every `CHANGE_ME` value with a long random secret (e.g. `openssl rand -base64 48`). The API refuses to start with a short or placeholder `JWT_SECRET`. Compose builds `DATABASE_URL` itself from the `POSTGRES_*` values.
3. Run `docker compose up --build -d`.
4. Open `http://localhost:3000`.
5. API health: `http://localhost:8000/health/live` and `/health/ready` (checks Postgres and Redis). Market service: `http://localhost:8100/health/ready`, `/quotes`, `/stats`.
6. Create the administrator: the **first** `POST /auth/register` becomes admin; after that registration requires an admin token. Then `POST /auth/login` and `GET /auth/me`.
   API docs (`/docs`) are only served when `APP_ENV=development`.

The frontend currently contains a Phase 1 status dashboard, not a trading terminal.
No broker or exchange credentials are required for Phase 1.

## Local development
Backend:
```bash
cd apps/api
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://USER:PASS@localhost:5432/DB JWT_SECRET=<32+ random chars>
alembic upgrade head
pytest            # tests use SQLite, no services needed
uvicorn app.main:app --reload
```

Frontend:
```bash
cd apps/web
npm install
npm run dev
```

## Security notes
- Do not expose PostgreSQL or Redis ports publicly.
- Keep `.env` out of Git.
- Use HTTPS/reverse proxy before remote access.
- Use a VPN or private network for the Windows MT5 gateway.
- This scaffold does not contain live-trading functionality.
- Before any future live mode, implement independent risk authorization, broker reconciliation, idempotent order submission, audit trails, kill switch, and formal testing.

## Operations
Reset a forgotten password (asks for the email and a new password; the password is not echoed):
```bash
docker compose exec api python -c "
import getpass
from sqlalchemy import select
from app.db import SessionLocal
from app.models import User
from app.security import hash_password
email = input('Account email: ').strip().lower()
pw = getpass.getpass('New password (at least 12 characters): ')
db = SessionLocal(); u = db.scalar(select(User).where(User.email == email))
if not u: raise SystemExit('No such account.')
u.password_hash = hash_password(pw); u.is_active = True
db.commit(); print('Password updated for', u.email)
"
docker compose restart api   # also clears any login lockout
```
Acceptance check: `./scripts/verify-phase1.sh`. Full guide: `docs/SETUP.md`.

## Planned services
`market-data`, `ai-analyst`, `ml-engine`, `signal-engine`, `risk-engine`,
`execution-engine`, `portfolio-manager`, `backtesting-engine`, `mt5-gateway`,
`crypto-exchanges`, `paper-broker`.

## Fast trading upgrade (v0.2)
See `docs/FAST_EXECUTION_ARCHITECTURE.md` and `docs/FAST_EXECUTION_ROADMAP.md` for the approved scalping + ultra-fast architecture across Forex and crypto (design only; execution stays demo/paper).

## Repository map
See `docs/IMPLEMENTATION_SPEC.md` and `docs/PHASE_1_CHECKLIST.md`.
