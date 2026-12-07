"""MT5 gateway hub: accepts OUTBOUND connections from Windows agents (one per broker terminal/account).

Read-only by construction:
  * the hub only ever sends `challenge` and `ack`; there is no message that carries a trading command,
  * accounts that are not DEMO are refused and disconnected,
  * agents authenticate with an HMAC challenge-response (shared secret never crosses the wire).
Agents report heartbeat, account state, positions and ticks. Ticks flow into the normal quote pipeline.
"""
import asyncio
import hashlib
import hmac
import json
import logging
import re
import secrets as pysecrets
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from .events import Quote

log = logging.getLogger("kbt.hub")

MAX_MESSAGE_BYTES = 64 * 1024
IDLE_TIMEOUT_S = 45
MAX_INVALID = 50
SYMBOL_RE = re.compile(r"^[A-Z0-9._/-]{2,20}$")          # canonical names we publish prices under
BROKER_SYMBOL_RE = re.compile(r"^[A-Za-z0-9._#/-]{2,24}$")  # raw broker names (XAUUSD.m, EURUSDm, GOLD#)
AGENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
MIN_SECRET = 32


def parse_agents(spec: str) -> dict[str, str]:
    """'id1:secret1,id2:secret2' -> {id: secret}. Weak secrets are refused outright."""
    out: dict[str, str] = {}
    for part in filter(None, (p.strip() for p in (spec or "").split(","))):
        agent_id, _, secret = part.partition(":")
        if not AGENT_ID_RE.match(agent_id):
            raise ValueError(f"bad agent id {agent_id!r}")
        if len(secret) < MIN_SECRET or "CHANGE_ME" in secret.upper():
            raise ValueError(f"secret for agent {agent_id!r} must be at least {MIN_SECRET} random characters")
        out[agent_id] = secret
    return out


def signature(secret: str, nonce: str, agent_id: str) -> str:
    return hmac.new(secret.encode(), f"{nonce}:{agent_id}".encode(), hashlib.sha256).hexdigest()


def _dec(v) -> Optional[Decimal]:
    try:
        d = Decimal(str(v))
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


class AgentState:
    def __init__(self, agent_id: str):
        self.agent_id = agent_id
        self.connected = False
        self.hello: dict = {}
        self.account: dict = {}
        self.positions: list = []
        self.last_seen = 0.0
        self.ticks = 0
        self.invalid = 0
        self.blocked: Optional[str] = None
        self.ws: Optional[WebSocket] = None

    def public(self) -> dict:
        age = time.monotonic() - self.last_seen if self.last_seen else None
        return {"agent_id": self.agent_id, "connected": self.connected, "blocked": self.blocked,
                "broker": self.hello.get("broker"), "server": self.hello.get("server"),
                "login": self.hello.get("login"), "environment": "demo" if self.connected else None,
                "last_seen_age_s": None if age is None else round(age, 1), "ticks": self.ticks,
                "invalid_messages": self.invalid, "account": self.account, "positions": self.positions[:50]}


class AgentRegistry:
    def __init__(self, secrets: dict[str, str]):
        self.secrets = secrets
        self.agents: dict[str, AgentState] = {a: AgentState(a) for a in secrets}

    def snapshot(self) -> list[dict]:
        return [s.public() for s in self.agents.values()]


def make_hub_app(registry: AgentRegistry, runtime) -> FastAPI:
    app = FastAPI(title="KB Trader MT5 hub", docs_url=None, redoc_url=None, openapi_url=None)

    async def reject(ws: WebSocket, code: int, why: str):
        await asyncio.sleep(1.0)  # slow down guessing
        await ws.close(code=code, reason=why)

    @app.websocket("/agent/ws")
    async def agent_ws(ws: WebSocket):
        await ws.accept()
        nonce = pysecrets.token_hex(16)
        await ws.send_json({"type": "challenge", "nonce": nonce})
        try:
            hello = json.loads(await asyncio.wait_for(ws.receive_text(), 10))
        except Exception:
            return await reject(ws, 4400, "bad hello")
        agent_id = str(hello.get("agent_id", ""))
        secret = registry.secrets.get(agent_id)
        expected = signature(secret, nonce, agent_id) if secret else ""
        if (hello.get("type") != "hello" or not secret
                or not hmac.compare_digest(str(hello.get("sig", "")), expected)):
            log.warning("agent auth failed for %r", agent_id[:32])
            return await reject(ws, 4401, "authentication failed")
        if str(hello.get("account", {}).get("trade_mode", "")).upper() != "DEMO":
            st = registry.agents[agent_id]
            st.blocked = "Refused: this MT5 account is not a DEMO account."
            log.error("agent %s refused: non-demo account", agent_id)
            return await reject(ws, 4403, "demo accounts only")

        st = registry.agents[agent_id]
        if st.ws is not None:  # a reconnect replaces the old connection
            try:
                await st.ws.close(code=4000, reason="replaced")
            except Exception:
                pass
        st.ws, st.connected, st.blocked, st.invalid = ws, True, None, 0
        st.hello = {k: str(hello.get(k, ""))[:64] for k in ("broker", "server", "login")}
        st.last_seen = time.monotonic()
        _set_account(st, hello.get("account", {}))
        await ws.send_json({"type": "ack"})
        log.info("agent %s connected (%s / %s)", agent_id, st.hello.get("broker"), st.hello.get("login"))
        try:
            while True:
                text = await asyncio.wait_for(ws.receive_text(), IDLE_TIMEOUT_S)
                if len(text) > MAX_MESSAGE_BYTES:
                    return await ws.close(code=1009)
                st.last_seen = time.monotonic()
                if not _handle(st, text, runtime):
                    st.invalid += 1
                    if st.invalid > MAX_INVALID:
                        return await ws.close(code=1008, reason="too many invalid messages")
                if st.blocked:
                    return await ws.close(code=4403, reason="demo accounts only")
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        finally:
            if st.ws is ws:
                st.connected, st.ws = False, None
            log.info("agent %s disconnected", agent_id)

    return app


def _set_account(st: AgentState, a: dict) -> None:
    if str(a.get("trade_mode", "")).upper() != "DEMO":
        st.blocked = "Refused: this MT5 account is not a DEMO account."
        return
    out = {"trade_mode": "DEMO", "currency": str(a.get("currency", ""))[:8],
           "leverage": a.get("leverage") if isinstance(a.get("leverage"), int) else None}
    for k in ("balance", "equity", "margin", "free_margin", "profit"):
        d = _dec(a.get(k))
        if d is not None:
            out[k] = format(d, "f")
    st.account = out


def _handle(st: AgentState, text: str, runtime) -> bool:
    """Returns False for a message that is malformed or of an unknown type."""
    try:
        m = json.loads(text)
        t = m.get("type")
    except (ValueError, AttributeError):
        return False
    if t == "heartbeat":
        return True
    if t == "account":
        _set_account(st, m)
        return True
    if t == "positions":
        rows = []
        for p in m.get("positions", [])[:50]:
            if isinstance(p, dict) and BROKER_SYMBOL_RE.match(str(p.get("symbol", ""))):
                rows.append({"ticket": str(p.get("ticket", ""))[:20], "symbol": p["symbol"],
                             "side": "buy" if p.get("side") == "buy" else "sell",
                             **{k: format(d, "f") for k in ("volume", "price_open", "profit")
                                if (d := _dec(p.get(k))) is not None}})
        st.positions = rows
        return True
    if t == "tick":
        sym, bid, ask = str(m.get("symbol", "")), _dec(m.get("bid")), _dec(m.get("ask"))
        if not SYMBOL_RE.match(sym) or bid is None or ask is None:
            return False
        now = datetime.now(timezone.utc)
        # Broker tick times are in the broker's server timezone, not UTC, so they are not trusted here;
        # freshness is judged by when the hub received the tick.
        q = Quote(event_time_utc=now, received_time_utc=now, source="mt5-agent",
                  venue=f"mt5:{st.agent_id}", instrument_id=sym, bid=bid, ask=ask)
        st.ticks += 1
        runtime.ingest(q)
        return True
    return False
