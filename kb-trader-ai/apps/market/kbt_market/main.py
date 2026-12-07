import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from .binance import VENUE, BinanceWsSource, canonical, normalize
from .bus import NatsBus
from .cache import QuoteCache
from .runtime import MarketRuntime

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("kbt.market")

SYMBOLS = [s.strip() for s in os.getenv("MARKET_SYMBOLS", "BTCUSDT,ETHUSDT").split(",") if s.strip()]
WS_URL = os.getenv("MARKET_WS_URL", "wss://stream.binance.com:9443/stream")
NATS_URL = os.getenv("NATS_URL", "nats://nats:4222")
MAX_AGE_MS = int(os.getenv("MARKET_MAX_QUOTE_AGE_MS", "2000"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    bus = NatsBus(NATS_URL)
    bus_task = asyncio.create_task(bus.run_until_ready())  # cache works meanwhile; /health/ready reports it
    source = BinanceWsSource(WS_URL, SYMBOLS)
    cache = QuoteCache(max_age_ms=MAX_AGE_MS)
    runtime = MarketRuntime(source.messages, normalize, cache, bus)
    runtime.start()
    app.state.source, app.state.cache, app.state.runtime, app.state.bus = source, cache, runtime, bus
    yield
    await runtime.stop()
    bus_task.cancel()
    await asyncio.gather(bus_task, return_exceptions=True)
    await bus.close()


app = FastAPI(title="KB Trader market service", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None,
              lifespan=lifespan)


@app.get("/health/live")
def live():
    return {"status": "alive", "service": "kb-trader-market"}


@app.get("/health/ready")
def ready():
    s, c, bus = app.state.source, app.state.cache, app.state.bus
    missing = [canonical(x) for x in SYMBOLS if c.fresh(VENUE, canonical(x)) is None]
    problems = []
    if not s.connected:
        problems.append("feed disconnected")
    if missing:
        problems.append(f"no fresh quote: {', '.join(missing)}")
    if not bus.connected:
        problems.append("event bus disconnected")
    if problems:
        raise HTTPException(status_code=503, detail="; ".join(problems))
    return {"status": "ready"}


@app.get("/quotes")
def quotes():
    return app.state.cache.snapshot()


@app.get("/stats")
def stats():
    s = app.state.source
    return {**app.state.runtime.stats(), "feed": {"connected": s.connected, "reconnects": s.reconnects,
                                                  "last_error": s.last_error},
            "bus_connected": app.state.bus.connected}
