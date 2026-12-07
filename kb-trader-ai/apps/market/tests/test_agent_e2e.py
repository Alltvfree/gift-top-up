"""Runs the REAL Windows agent code against the REAL hub (over a real socket) with a fake MT5 terminal."""
import asyncio
import socket
import sys
from pathlib import Path

import uvicorn

from kbt_market.bus import MemoryBus
from kbt_market.cache import QuoteCache
from kbt_market.hub import AgentRegistry, make_hub_app
from kbt_market.runtime import MarketRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "agents" / "mt5-gateway"))
import agent  # noqa: E402

SECRET = "e" * 40


class FakeTerminal:
    def __init__(self, mode="DEMO"):
        self.mode, self.n = mode, 0
        self.sent_orders = []  # must stay empty: the agent has no way to trade

    def initialize(self): pass
    def shutdown(self): pass

    def account(self):
        return {"login": "777", "server": "Fake-Demo", "trade_mode": self.mode, "currency": "USD", "leverage": 100,
                "balance": "5000.00", "equity": "5010.00", "margin": "0", "free_margin": "5010.00", "profit": "10.00"}

    def positions(self):
        return [{"ticket": "1", "symbol": "XAUUSD.m", "side": "buy", "volume": "0.01", "price_open": "2640.1", "profit": "1.0"}]

    def tick(self, sym):
        self.n += 1
        return (f"{2650 + self.n % 7}.10", f"{2650 + self.n % 7}.40") if sym == "XAUUSD.m" else None


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def start_hub():
    async def nothing():
        if False:
            yield ""
    rt = MarketRuntime(nothing, lambda r, t: None, QuoteCache(), MemoryBus())
    reg = AgentRegistry({"e2e": SECRET})
    port = free_port()
    srv = uvicorn.Server(uvicorn.Config(make_hub_app(reg, rt), host="127.0.0.1", port=port, log_level="error"))
    srv.install_signal_handlers = lambda: None
    task = asyncio.create_task(srv.serve())
    while not srv.started:
        await asyncio.sleep(0.02)
    return srv, task, reg, rt, port


async def test_real_agent_talks_to_real_hub():
    srv, task, reg, rt, port = await start_hub()
    cfg = {"hub_url": f"ws://127.0.0.1:{port}/agent/ws", "agent_id": "e2e", "secret": SECRET, "broker": "Fake",
           "symbols": {"XAUUSD": "XAUUSD.m", "EURUSD": "EURUSD"}, "tick_interval_s": 0.02, "state_interval_s": 0.1}
    term = FakeTerminal()
    run = asyncio.create_task(agent.run(cfg, term))
    for _ in range(100):
        await asyncio.sleep(0.05)
        if rt.cache.latest("mt5:e2e", "XAUUSD") and reg.agents["e2e"].positions:
            break
    snap = reg.snapshot()[0]
    assert snap["connected"] and snap["login"] == "777" and snap["account"]["balance"] == "5000.00"
    assert snap["positions"][0]["symbol"] == "XAUUSD.m" and snap["ticks"] > 1
    q = rt.cache.latest("mt5:e2e", "XAUUSD")
    assert q is not None and str(q.ask).endswith(".40")
    assert rt.cache.latest("mt5:e2e", "EURUSD") is None  # terminal returned no tick for it
    assert term.sent_orders == []
    run.cancel(); srv.should_exit = True
    await asyncio.gather(run, task, return_exceptions=True)


async def test_agent_refuses_to_run_against_a_real_account():
    import pytest
    cfg = {"hub_url": "ws://127.0.0.1:1/agent/ws", "agent_id": "e2e", "secret": SECRET, "symbols": {}}
    with pytest.raises(SystemExit) as e:
        await agent.run(cfg, FakeTerminal(mode="REAL"))
    assert "REAL" in str(e.value) and "DEMO" in str(e.value)


async def test_agent_with_wrong_secret_is_rejected_by_hub():
    srv, task, reg, rt, port = await start_hub()
    cfg = {"hub_url": f"ws://127.0.0.1:{port}/agent/ws", "agent_id": "e2e", "secret": "w" * 40, "broker": "Fake",
           "symbols": {"XAUUSD": "XAUUSD.m"}, "tick_interval_s": 0.02}
    run = asyncio.create_task(agent.run(cfg, FakeTerminal()))
    await asyncio.sleep(2.5)
    assert not reg.agents["e2e"].connected and rt.cache.latest("mt5:e2e", "XAUUSD") is None
    run.cancel(); srv.should_exit = True
    await asyncio.gather(run, task, return_exceptions=True)
