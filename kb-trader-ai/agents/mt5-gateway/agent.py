"""KB Trader MT5 gateway agent (read-only, demo only).

Connects OUT to your Ubuntu server, proves it knows the shared secret (HMAC challenge-response; the secret
is never sent), then streams heartbeat, account state, positions and ticks from the logged-in MT5 terminal.
It never sends orders, and it ignores every message from the server except the authentication handshake.
Run:  python agent.py [agent.toml]
"""
import asyncio
import hashlib
import hmac
import json
import logging
import sys
import tomllib

import websockets

log = logging.getLogger("kbt.agent")


def signature(secret: str, nonce: str, agent_id: str) -> str:
    return hmac.new(secret.encode(), f"{nonce}:{agent_id}".encode(), hashlib.sha256).hexdigest()


async def session(cfg: dict, terminal) -> None:
    account = terminal.account()
    if account["trade_mode"] != "DEMO":
        raise SystemExit(f"REFUSING TO RUN: the logged-in MT5 account is {account['trade_mode']}, not DEMO. "
                         "Log the terminal in to a demo account.")
    async with websockets.connect(cfg["hub_url"], max_size=65536, ping_interval=20, open_timeout=10) as ws:
        challenge = json.loads(await asyncio.wait_for(ws.recv(), 10))
        await ws.send(json.dumps({
            "type": "hello", "agent_id": cfg["agent_id"], "broker": cfg.get("broker", ""),
            "server": account["server"], "login": account["login"], "account": account,
            "sig": signature(cfg["secret"], challenge["nonce"], cfg["agent_id"])}))
        ack = json.loads(await asyncio.wait_for(ws.recv(), 10))
        if ack.get("type") != "ack":
            raise ConnectionError("hub did not accept this agent")
        log.info("connected to hub as %s (DEMO account %s)", cfg["agent_id"], account["login"])
        symbols: dict[str, str] = cfg["symbols"]  # canonical -> broker symbol
        last: dict[str, tuple] = {}

        async def drain():  # read and discard anything the server sends (it can only send ack/close)
            async for _ in ws:
                pass

        async def ticks():
            while True:
                for canonical, broker_sym in symbols.items():
                    t = terminal.tick(broker_sym)
                    if t and last.get(canonical) != t:
                        last[canonical] = t
                        await ws.send(json.dumps({"type": "tick", "symbol": canonical, "bid": t[0], "ask": t[1]}))
                await asyncio.sleep(cfg.get("tick_interval_s", 0.1))

        async def state():
            while True:
                await ws.send(json.dumps({"type": "account", **terminal.account()}))
                await ws.send(json.dumps({"type": "positions", "positions": terminal.positions()}))
                await ws.send(json.dumps({"type": "heartbeat"}))
                await asyncio.sleep(cfg.get("state_interval_s", 5))

        tasks = [asyncio.create_task(c()) for c in (drain, ticks, state)]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for d in done:
                d.result()
        finally:
            for t in tasks:
                t.cancel()


async def run(cfg: dict, terminal) -> None:
    delay = 1.0
    while True:
        try:
            await session(cfg, terminal)
            delay = 1.0
        except SystemExit:
            raise
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("disconnected: %s; retrying in %.0fs", e, delay)
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30.0)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    path = sys.argv[1] if len(sys.argv) > 1 else "agent.toml"
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    if len(cfg.get("secret", "")) < 32 or cfg["secret"].startswith("PASTE"):
        raise SystemExit("Set a real secret in agent.toml (printed by add-mt5-agent.sh on the server).")
    from terminal import MT5Terminal
    term = MT5Terminal(cfg.get("terminal_path"))
    term.initialize()
    try:
        asyncio.run(run(cfg, term))
    except KeyboardInterrupt:
        pass
    finally:
        term.shutdown()


if __name__ == "__main__":
    main()
