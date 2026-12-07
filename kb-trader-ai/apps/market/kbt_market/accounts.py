"""Read-only demo-account connections.

NOTHING here can place, modify or cancel an order: the Binance client only issues GET /api/v3/account
and refuses any host other than the Spot Testnet; the MT5 hub protocol has no command messages.
"""
import asyncio
import hashlib
import hmac
import logging
import time
from decimal import Decimal, InvalidOperation
from typing import Callable, Optional
from urllib.parse import urlencode

import httpx

log = logging.getLogger("kbt.accounts")

TESTNET_URL = "https://testnet.binance.vision"
ALLOWED_BASE_URLS = {TESTNET_URL}   # mainnet hosts are deliberately absent
ALLOWED_PATHS = {"/api/v3/account"}  # read-only; there is no order endpoint in this list


def sign(query: str, secret: str) -> str:
    return hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()


class BinanceTestnet:
    def __init__(self, api_key: str, api_secret: str, base_url: str = TESTNET_URL,
                 transport: Optional[httpx.AsyncBaseTransport] = None, clock: Callable[[], float] = time.time):
        if base_url.rstrip("/") not in ALLOWED_BASE_URLS:
            raise ValueError("Refusing to connect: only the Binance Spot Testnet is allowed in this release.")
        if not api_key or not api_secret:
            raise ValueError("Missing testnet API key or secret.")
        self.base_url, self._key, self._secret, self._clock = base_url.rstrip("/"), api_key, api_secret, clock
        self._http = httpx.AsyncClient(base_url=self.base_url, timeout=8.0, transport=transport)

    async def _get(self, path: str, params: dict) -> dict:
        if path not in ALLOWED_PATHS:
            raise PermissionError(f"path not allowed: {path}")
        params = {**params, "timestamp": int(self._clock() * 1000), "recvWindow": 5000}
        query = urlencode(params)
        r = await self._http.request("GET", f"{path}?{query}&signature={sign(query, self._secret)}",
                                     headers={"X-MBX-APIKEY": self._key})
        if r.status_code != 200:
            try:
                msg = r.json().get("msg", "")
            except Exception:
                msg = ""
            raise RuntimeError(f"HTTP {r.status_code} {msg}"[:160])
        return r.json()

    async def account(self) -> dict:
        d = await self._get("/api/v3/account", {"omitZeroBalances": "true"})
        balances = []
        for b in d.get("balances", []):
            try:
                free, locked = Decimal(b["free"]), Decimal(b["locked"])
            except (KeyError, InvalidOperation):
                continue
            if free or locked:
                balances.append({"asset": b["asset"], "free": format(free.normalize(), "f"),
                                 "locked": format(locked.normalize(), "f")})
        return {"kind": "binance-spot-testnet", "environment": "demo", "can_trade": bool(d.get("canTrade")),
                "account_type": d.get("accountType"), "balances": balances[:50]}

    async def close(self):
        await self._http.aclose()


class AccountStore:
    """Latest status of every demo connection, for the dashboard. Strings only (decimal-safe)."""

    def __init__(self):
        self.binance: dict = {"configured": False}
        self.hub = None  # set by main: the MT5 AgentRegistry

    def snapshot(self) -> dict:
        return {"binance_testnet": self.binance, "mt5_agents": self.hub.snapshot() if self.hub else []}


async def poll_binance(client: BinanceTestnet, store: AccountStore, every_s: float = 15.0) -> None:
    store.binance = {"configured": True, "connected": False, "error": None, "environment": "demo"}
    backoff = every_s
    while True:
        try:
            acct = await client.account()
            store.binance = {"configured": True, "connected": True, "error": None,
                             "fetched_at": time.time(), **acct}
            backoff = every_s
        except asyncio.CancelledError:
            raise
        except Exception as e:  # never log the key/secret; the message is already truncated and header-free
            store.binance = {**store.binance, "connected": False, "error": str(e)[:160]}
            log.warning("binance testnet poll failed: %s", str(e)[:160])
            backoff = min(backoff * 2, 120.0)
        await asyncio.sleep(backoff)
