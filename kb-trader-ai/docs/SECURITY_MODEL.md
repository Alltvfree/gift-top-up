# Security Model — Phase 1

## Trust boundaries
Browser -> API; API -> private PostgreSQL/Redis; future Windows MT5 gateway -> authenticated outbound API; future exchange adapters -> provider APIs.

## Current scaffold limitations
The included register/login endpoints are a development foundation only. There is no refresh-token rotation, MFA, account lockout, email verification, full RBAC, gateway identity, secret vault, or live execution. Do not expose this service publicly as-is.

## Required before internet exposure
1. Replace all secrets; keep `.env` out of source control.
2. Add TLS reverse proxy, strict host validation, secure headers and rate limits.
3. Add MFA, refresh-token rotation, session revocation, login throttling and audit events.
4. Add secret manager/encryption and gateway mTLS or signed short-lived credentials.
5. Add dependency scanning, container scanning, backups and restore drills.
6. Keep Postgres and Redis private.
