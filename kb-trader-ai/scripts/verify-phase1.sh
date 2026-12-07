#!/usr/bin/env bash
# Phase 1 acceptance check. Run from the kb-trader-ai folder on the host:  ./scripts/verify-phase1.sh
# Read-only: it changes nothing. Exit code 1 if any check FAILs (WARNs are advice).
cd "$(dirname "$0")/.." || exit 2
pass=0; warn=0; fail=0
ok()   { printf '  \033[32mPASS\033[0m  %s\n' "$1"; pass=$((pass+1)); }
wr()   { printf '  \033[33mWARN\033[0m  %s\n' "$1"; warn=$((warn+1)); }
bad()  { printf '  \033[31mFAIL\033[0m  %s\n' "$1"; fail=$((fail+1)); }
env_get() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2-; }

echo "Configuration (.env)"
if [ ! -f .env ]; then bad ".env not found (cp .env.example .env)"; else
  grep -q CHANGE_ME .env && bad "placeholder CHANGE_ME values remain in .env" || ok "no CHANGE_ME placeholders"
  [ "$(stat -c %a .env)" = "600" ] && ok ".env permissions are 600" || wr ".env permissions are $(stat -c %a .env); run: chmod 600 .env"
  js=$(env_get JWT_SECRET); [ "${#js}" -ge 32 ] && ok "JWT_SECRET is 32+ characters" || bad "JWT_SECRET shorter than 32 characters"
  [ "$(env_get TRADING_MODE)" = "demo" ] && ok "TRADING_MODE=demo" || bad "TRADING_MODE is not demo"
  [ "$(env_get LIVE_TRADING_ENABLED)" = "false" ] && ok "LIVE_TRADING_ENABLED=false" || bad "LIVE_TRADING_ENABLED is not false"
  [ "$(env_get CRYPTO_FUTURES_ENABLED)" = "false" ] && ok "CRYPTO_FUTURES_ENABLED=false" || bad "CRYPTO_FUTURES_ENABLED is not false"
  git check-ignore -q .env && ok ".env is git-ignored" || wr ".env is not git-ignored"
fi

echo "Containers"
for s in postgres redis nats api web market; do
  st=$(docker compose ps --format '{{.Service}} {{.Status}}' 2>/dev/null | awk -v s="$s" '$1==s{ $1=""; print }')
  case "$st" in *Up*unhealthy*|*Restarting*|"") bad "$s: ${st:-not running}";; *) ok "$s:${st}";; esac
done

# Right after `docker compose up` the API is still migrating and the feed is still connecting,
# so give each service up to 90 s to answer before judging it.
wait_http() { for _ in $(seq 1 45); do [ "$(curl -s -m 2 -o /dev/null -w '%{http_code}' "$1")" != "000" ] && return 0; sleep 2; done; return 1; }
wait_ready() { for _ in $(seq 1 45); do curl -s -m 2 "$1" | grep -q '"status":"ready"' && return 0; sleep 2; done; return 1; }

echo "Services"
API="127.0.0.1:$(env_get API_PORT)"; [ "$(env_get API_PORT)" ] || API="127.0.0.1:8000"
MKT="127.0.0.1:$(env_get MARKET_PORT)"; [ "$(env_get MARKET_PORT)" ] || MKT="127.0.0.1:8100"
wait_ready "http://$API/health/ready"
r=$(curl -s -m 5 "http://$API/health/ready"); echo "$r" | grep -q '"status":"ready"' && ok "API ready (Postgres + Redis connected)" || bad "API not ready: $r"
wait_ready "http://$MKT/health/ready"
r=$(curl -s -m 5 "http://$MKT/health/ready"); echo "$r" | grep -q '"status":"ready"' && ok "market service ready (live feed, fresh quotes, event bus)" || wr "market service not ready: $r"
WEBP=$(env_get WEB_PORT); WEBP=${WEBP:-3000}
WEBH=$(env_get WEB_BIND); { [ -z "$WEBH" ] || [ "$WEBH" = "0.0.0.0" ]; } && WEBH=127.0.0.1   # the dashboard listens on WEB_BIND
wait_http "http://$WEBH:$WEBP/login"
c=$(curl -s -m 5 -o /dev/null -w '%{http_code}' "http://$WEBH:$WEBP/login"); [ "$c" = "200" ] && ok "web serves the sign-in page" || bad "web /login returned $c"
c=$(curl -s -m 5 -o /dev/null -w '%{http_code}' "http://$WEBH:$WEBP/api/quotes"); [ "$c" = "401" ] && ok "prices endpoint refuses anonymous requests" || bad "/api/quotes returned $c without sign-in (expected 401)"
docker compose exec -T api alembic current 2>/dev/null | grep -q "0003_sessions_mfa" && ok "database migrations at head (0003)" || bad "database migrations not at head"

echo "Network exposure"
for p in 5432 6379 4222 8222 8000 8100; do
  ss -ltn 2>/dev/null | awk '{print $4}' | grep -E "^(0\.0\.0\.0|\[::\]|\*):$p$" -q && bad "port $p is listening on all interfaces" || true
done
ss -ltn 2>/dev/null | awk '{print $4}' | grep -Eq '^(0\.0\.0\.0|\[::\]|\*):(5432|6379|4222|8222)$' || ok "Postgres, Redis and NATS are not published"
bind=$(env_get WEB_BIND); [ -z "$bind" ] || [ "$bind" = "127.0.0.1" ] && ok "dashboard bound to this machine only" || wr "dashboard published on $bind over plain HTTP (fine on a trusted LAN; use HTTPS for anything else)"

echo "Host hardening (advice)"
if command -v ufw >/dev/null; then
  sudo -n ufw status 2>/dev/null | grep -q "Status: active" && ok "UFW firewall active" || wr "UFW not active or needs sudo (sudo ufw status)"
else wr "ufw not installed (sudo apt install ufw)"; fi
[ -f deploy/Caddyfile ] && grep -q "example.com" deploy/Caddyfile && wr "HTTPS not configured yet (deploy/Caddyfile still has example.com)" || ok "HTTPS proxy configured"

echo; echo "Result: $pass passed, $warn warnings, $fail failed"
[ "$fail" -eq 0 ]
