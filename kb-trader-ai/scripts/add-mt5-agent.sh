#!/usr/bin/env bash
# Register a Windows MT5 agent with the hub. Usage: ./scripts/add-mt5-agent.sh <agent-id> [bind-address]
# Writes MT5_AGENTS (and the hub bind address) into .env and prints the agent's secret ONCE.
set -euo pipefail
cd "$(dirname "$0")/.."
id="${1:?usage: $0 <agent-id> [bind-address]}"
[[ "$id" =~ ^[A-Za-z0-9_-]{1,32}$ ]] || { echo "agent id: letters, digits, - and _ only (max 32)"; exit 1; }
[ -f .env ] || { echo ".env not found"; exit 1; }
secret=$(openssl rand -hex 24)
current=$(grep -E '^MT5_AGENTS=' .env | tail -1 | cut -d= -f2- || true)
kept=$(echo "$current" | tr ',' '\n' | grep -v "^${id}:" | grep -v '^$' | paste -sd, - || true)
new="${kept:+$kept,}${id}:${secret}"
if grep -qE '^MT5_AGENTS=' .env; then sed -i "s|^MT5_AGENTS=.*|MT5_AGENTS=${new}|" .env; else echo "MT5_AGENTS=${new}" >> .env; fi
if [ -n "${2:-}" ]; then
  if grep -qE '^MT5_HUB_BIND=' .env; then sed -i "s|^MT5_HUB_BIND=.*|MT5_HUB_BIND=$2|" .env; else echo "MT5_HUB_BIND=$2" >> .env; fi
fi
chmod 600 .env
echo "Agent '$id' registered. Put these in agent.toml on the Windows machine (shown once):"
echo "  agent_id = \"$id\""
echo "  secret   = \"$secret\""
echo "Then apply:  docker compose up -d market"
