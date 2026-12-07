"""Binance spot public market data (no API key needed): bookTicker normaliser + WebSocket source.

bookTicker carries no provider timestamp, so event_time_utc == received_time_utc and the
STALE_EVENT check cannot fire for this feed; staleness is enforced by the cache's age check.
"""
import asyncio
import json
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import AsyncIterator, Optional

from .events import Quote

log = logging.getLogger("kbt.binance")
VENUE = "binance"
_QUOTES = ("USDT", "USDC", "BUSD", "BTC", "ETH")


def canonical(symbol: str) -> str:
    s = symbol.upper()
    for q in _QUOTES:
        if s.endswith(q) and len(s) > len(q):
            return f"{s[:-len(q)]}/{q}"
    return s


def normalize(raw: str, received: datetime) -> Optional[Quote]:
    """Parse one combined-stream bookTicker frame. Returns None for non-quote/garbage frames."""
    try:
        msg = json.loads(raw)
        d = msg.get("data", msg)
        if not all(k in d for k in ("s", "b", "a")):
            return None
        return Quote(
            event_time_utc=received, received_time_utc=received,
            source="binance-ws-bookTicker", venue=VENUE, instrument_id=canonical(d["s"]),
            bid=Decimal(d["b"]), ask=Decimal(d["a"]),
            bid_size=Decimal(d["B"]) if "B" in d else None,
            ask_size=Decimal(d["A"]) if "A" in d else None,
            sequence=int(d["u"]) if "u" in d else None,
        )
    except (ValueError, TypeError, InvalidOperation, AttributeError):
        return None


class BinanceWsSource:
    """Persistent connection with exponential-backoff reconnect. Yields raw text frames."""

    def __init__(self, url: str, symbols: list[str]):
        streams = "/".join(f"{s.lower()}@bookTicker" for s in symbols)
        self.url = f"{url}?streams={streams}"
        self.connected = False
        self.reconnects = 0
        self.last_error: Optional[str] = None

    async def messages(self) -> AsyncIterator[str]:
        import websockets
        delay = 1.0
        while True:
            try:
                async with websockets.connect(self.url, ping_interval=20, ping_timeout=20, max_size=2**20) as ws:
                    self.connected, delay = True, 1.0
                    log.info("connected %s", self.url)
                    async for frame in ws:
                        yield frame if isinstance(frame, str) else frame.decode()
            except asyncio.CancelledError:
                self.connected = False
                raise
            except Exception as e:  # network, TLS, protocol: reconnect
                self.last_error = f"{type(e).__name__}: {e}"[:200]
                log.warning("feed error: %s", self.last_error)
            self.connected = False
            self.reconnects += 1
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30.0)
