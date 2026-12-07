# Connecting demo accounts (read-only)

This release connects **demo** accounts and shows their state. It cannot place, change or cancel an order:
the hub protocol has no command messages, the Binance client only issues one read request, and non-demo
accounts are refused. Order placement comes later, behind the risk authority and order state machine
(see `FAST_EXECUTION_ROADMAP.md`, stages F4-F6).

What stays where:

| Secret | Lives on | Never goes to |
|---|---|---|
| MT5 demo login + password | your MetaTrader 5 terminal on Windows | the agent, the VM, this repo, chat |
| MT5 agent secret | `agent.toml` on Windows and `.env` on the VM | git, chat |
| Binance testnet key + secret | `.env` on the VM | git, chat |

---

## A. MT5 demo account (Windows PC + this VM)

You need: a Windows PC (or VM) that can reach the Ubuntu VM on your network, MetaTrader 5 installed, and a
demo account from your broker already logged in inside the terminal.

### 1. Register the agent on the VM
```bash
cd ~/gift-top-up/kb-trader-ai
git pull
./scripts/add-mt5-agent.sh mt5-demo-1 172.17.205.188     # second argument = the VM's LAN address
docker compose up -d market
```
It prints an `agent_id` and a `secret` **once**. Copy them to the Windows PC (not into chat). The hub now listens on
`172.17.205.188:8200`. Only authenticated agents can do anything there. If a firewall is on, allow that port from
your PC only: `sudo ufw allow from <PC-IP> to any port 8200 proto tcp`.

### 2. Set up the agent on Windows
1. Install Python 3.11+ from python.org (tick "Add to PATH").
2. Copy the folder `kb-trader-ai/agents/mt5-gateway` to the PC.
3. In that folder: `pip install -r requirements.txt`
4. Copy `agent.example.toml` to `agent.toml` and fill in `hub_url`, `agent_id`, `secret`, and the `[symbols]` table.
   Use the **exact symbol names from your terminal's Market Watch** (brokers add suffixes such as `XAUUSD.m`
   or `GOLD`). Left side = the name shown on the dashboard; right side = your broker's name.
5. Open MetaTrader 5 and make sure it is logged in to your **demo** account.
6. Run: `python agent.py`

You should see `connected to hub as mt5-demo-1 (DEMO account ...)`.

The agent **refuses to start** if the logged-in account is not a demo account, and the hub also refuses it.

### 3. Check
Open the dashboard: **Demo accounts** shows the MT5 card (equity, balance, margin, positions) and your symbols
appear under **Live prices**. Forex prices freeze when the market is closed (weekends) and then show as STALE;
that is correct.

Notes: ticks are timed by when the hub receives them, because MT5 tick timestamps use the broker's server
timezone, not UTC. The link is plain `ws://` on your LAN; account figures cross it unencrypted until HTTPS is set
up (`SETUP.md` section 3, then use `wss://`). It carries no passwords.

---

## B. Binance Spot Testnet

1. Go to https://testnet.binance.vision and sign in (GitHub login) and choose **Generate HMAC-SHA-256 Key**.
   Testnet funds are free and have no real value.
2. On the VM, put the key and secret in `.env` (type them in an editor on the VM; do not paste them into chat):
   ```bash
   nano .env      # set BINANCE_TESTNET_API_KEY= and BINANCE_TESTNET_API_SECRET=
   chmod 600 .env
   docker compose up -d market
   ```
3. The dashboard's **Demo accounts** shows "Binance Spot Testnet" with your test balances, refreshed every 15 s.

Safety: the connection is pinned to `https://testnet.binance.vision`; any other address (including the real
Binance) is refused at startup. The client can only request your account balances.

If it shows NOT CONNECTED, the card shows the reason (for example `HTTP 401 Invalid API-key` = wrong key; a network
error = the VM cannot reach the testnet host).

---

## Troubleshooting
| Symptom | Likely cause |
|---|---|
| Agent: `Could not attach to MetaTrader 5` | Terminal not running or not logged in; start it first |
| Agent: `REFUSING TO RUN ... not DEMO` | Logged in to a live account; log in to a demo account |
| Agent keeps reconnecting, hub log `agent auth failed` | `agent_id` / `secret` mismatch; re-run `add-mt5-agent.sh` (it issues a new secret) |
| Agent cannot reach the hub | `MT5_HUB_BIND` not set to the VM address, firewall, or wrong IP in `hub_url` |
| No prices for a symbol | Name not in Market Watch / wrong broker suffix in `[symbols]` |
| Hub log: `MT5 hub disabled: secret ... must be at least 32` | `MT5_AGENTS` in `.env` was edited by hand; use the script |
