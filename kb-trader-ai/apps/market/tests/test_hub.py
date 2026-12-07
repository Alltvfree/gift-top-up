import asyncio
import json

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from kbt_market.bus import MemoryBus
from kbt_market.cache import QuoteCache
from kbt_market.hub import AgentRegistry, make_hub_app, parse_agents, signature
from kbt_market.runtime import MarketRuntime

SECRET = "s" * 40
DEMO = {"trade_mode": "DEMO", "currency": "USD", "leverage": 100, "balance": "10000.00", "equity": "10012.50",
        "margin": "0", "free_margin": "10012.50", "profit": "12.50"}


@pytest.fixture
def hub():
    async def nothing():
        if False:
            yield ""
    rt = MarketRuntime(nothing, lambda r, t: None, QuoteCache(), MemoryBus())
    reg = AgentRegistry({"a1": SECRET})
    return TestClient(make_hub_app(reg, rt)), reg, rt


def connect(client, agent_id="a1", secret=SECRET, account=DEMO, **over):
    ws = client.websocket_connect("/agent/ws").__enter__()
    nonce = ws.receive_json()["nonce"]
    ws.send_text(json.dumps({"type": "hello", "agent_id": agent_id, "broker": "TestBroker", "server": "Demo-1",
                             "login": "123456", "account": account,
                             "sig": signature(secret, nonce, agent_id), **over}))
    return ws


def test_parse_agents_rejects_weak_secrets():
    assert parse_agents("a1:" + SECRET + ",b2:" + "t" * 40) == {"a1": SECRET, "b2": "t" * 40}
    assert parse_agents("") == {}
    for bad in ("a1:short", "a1:CHANGE_ME" + "x" * 40, "bad id:" + SECRET, ":" + SECRET):
        with pytest.raises(ValueError):
            parse_agents(bad)


def test_good_agent_connects_and_its_ticks_reach_the_quote_cache(hub):
    client, reg, rt = hub
    ws = connect(client)
    assert ws.receive_json() == {"type": "ack"}
    ws.send_text(json.dumps({"type": "tick", "symbol": "XAUUSD", "bid": "2650.12", "ask": "2650.45"}))
    ws.send_text(json.dumps({"type": "heartbeat"}))
    ws.send_text(json.dumps({"type": "positions", "positions": [
        {"ticket": 9, "symbol": "EURUSD", "side": "buy", "volume": "0.10", "price_open": "1.0850", "profit": "3.2"}]}))
    ws.send_text(json.dumps({"type": "account", **DEMO, "equity": "10099.00"}))
    for _ in range(50):  # let the server task consume
        if reg.agents["a1"].account.get("equity") == "10099.00":
            break
        asyncio.run(asyncio.sleep(0.02))
    q = rt.cache.latest("mt5:a1", "XAUUSD")
    assert q and str(q.bid) == "2650.12" and str(q.ask) == "2650.45"
    snap = reg.snapshot()[0]
    assert snap["connected"] and snap["environment"] == "demo" and snap["login"] == "123456"
    assert snap["account"]["equity"] == "10099.00" and snap["positions"][0]["symbol"] == "EURUSD"
    ws.close()


def test_wrong_secret_and_unknown_agent_are_refused(hub):
    client, reg, _ = hub
    for kw in ({"secret": "x" * 40}, {"agent_id": "nobody"}):
        ws = connect(client, **kw)
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401
    assert not reg.agents["a1"].connected


def test_signature_is_bound_to_a_fresh_nonce(hub):
    client, _, _ = hub
    ws = client.websocket_connect("/agent/ws").__enter__()
    ws.receive_json()
    old = signature(SECRET, "0" * 32, "a1")  # a captured signature from some earlier session
    ws.send_text(json.dumps({"type": "hello", "agent_id": "a1", "account": DEMO, "sig": old}))
    with pytest.raises(WebSocketDisconnect) as e:
        ws.receive_json()
    assert e.value.code == 4401


def test_real_money_account_is_refused(hub):
    client, reg, _ = hub
    for mode in ("REAL", "CONTEST", "UNKNOWN", ""):
        ws = connect(client, account={**DEMO, "trade_mode": mode})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4403
    assert not reg.agents["a1"].connected and "DEMO" in reg.agents["a1"].blocked


def test_account_flipping_to_real_mid_session_disconnects(hub):
    client, reg, _ = hub
    ws = connect(client)
    ws.receive_json()
    ws.send_text(json.dumps({"type": "account", **DEMO, "trade_mode": "REAL"}))
    with pytest.raises(WebSocketDisconnect) as e:
        ws.receive_json()
    assert e.value.code == 4403


def test_bad_ticks_and_garbage_are_dropped_and_counted(hub):
    client, reg, rt = hub
    ws = connect(client)
    ws.receive_json()
    for m in ({"type": "tick", "symbol": "xau usd", "bid": "1", "ask": "2"},
              {"type": "tick", "symbol": "XAUUSD", "bid": "abc", "ask": "2"},
              {"type": "tick", "symbol": "XAUUSD", "bid": "NaN", "ask": "2"},
              {"type": "tick", "symbol": "XAUUSD", "bid": "10", "ask": "9"},      # crossed
              {"type": "place_order", "symbol": "XAUUSD"},                          # not a thing
              ):
        ws.send_text(json.dumps(m))
    ws.send_text("not json")
    ws.send_text(json.dumps({"type": "heartbeat"}))
    for _ in range(50):
        if reg.agents["a1"].invalid >= 5:
            break
        asyncio.run(asyncio.sleep(0.02))
    assert rt.cache.latest("mt5:a1", "XAUUSD") is None
    assert reg.agents["a1"].invalid >= 5 and rt.cache.rejected["CROSSED_BOOK"] == 1
    ws.close()


def test_server_never_sends_anything_but_challenge_and_ack(hub):
    client, _, _ = hub
    ws = connect(client)
    assert ws.receive_json() == {"type": "ack"}
    ws.send_text(json.dumps({"type": "tick", "symbol": "EURUSD", "bid": "1.1", "ask": "1.2"}))
    ws.send_text(json.dumps({"type": "order", "side": "buy"}))
    ws.close()  # the hub's whole outbound vocabulary was: challenge, ack
