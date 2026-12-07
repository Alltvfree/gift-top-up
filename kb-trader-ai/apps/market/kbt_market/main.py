import asyncio
import uvicorn
import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from .binance import VENUE, BinanceWsSource, canonical, normalize
from .bus import NatsBus
from .cache import QuoteCache
from .accounts import AccountStore, BinanceTestnet, poll_binance
from .hub import AgentRegistry, make_hub_app, parse_agents
from .runtime import MarketRuntime

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("kbt.market")

SYMBOLS = [s.strip() for s in os.getenv("MARKET_SYMBOLS", "BTCUSDT,ETHUSDT").split(",") if s.strip()]
WS_URL = os.getenv("MARKET_WS_URL", "wss://stream.binance.com:9443/stream")
NATS_URL = os.getenv("NATS_URL", "nats://nats:4222")
MAX_AGE_MS = int(os.getenv("MARKET_MAX_QUOTE_AGE_MS", "2000"))
HUB_PORT = int(os.getenv("MT5_HUB_PORT", "8200"))


class _HubServer(uvicorn.Server):
    def install_signal_handlers(self):  # the main server owns signals
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    bus = NatsBus(NATS_URL)
    bus_task = asyncio.create_task(bus.run_until_ready())  # cache works meanwhile; /health/ready reports it
    source = BinanceWsSource(WS_URL, SYMBOLS)
    cache = QuoteCache(max_age_ms=MAX_AGE_MS)
    runtime = MarketRuntime(source.messages, normalize, cache, bus)
    runtime.start()
    store = AccountStore()
    app.state.store = store
    background: list[asyncio.Task] = []
    hub_server = None
    try:
        registry = AgentRegistry(parse_agents(os.getenv("MT5_AGENTS", "")))
    except ValueError as e:  # a weak or malformed secret must stop the hub, not silently weaken it
        log.error("MT5 hub disabled: %s", e)
        registry = AgentRegistry({})
    store.hub = registry
    if registry.secrets and os.getenv("TRADING_MODE", "demo") == "demo":
        hub_server = _HubServer(uvicorn.Config(make_hub_app(registry, runtime), host="0.0.0.0", port=HUB_PORT,
                                               log_level="warning", ws_max_size=65536))
        background.append(asyncio.create_task(hub_server.serve()))
        log.info("MT5 hub listening on :%d for agents: %s", HUB_PORT, ", ".join(registry.secrets))
    key, sec = os.getenv("BINANCE_TESTNET_API_KEY", ""), os.getenv("BINANCE_TESTNET_API_SECRET", "")
    if key or sec:
        try:
            client = BinanceTestnet(key, sec, os.getenv("BINANCE_TESTNET_URL", "https://testnet.binance.vision"))
            background.append(asyncio.create_task(poll_binance(client, store)))
        except ValueError as e:
            log.error("Binance testnet disabled: %s", e)
            store.binance = {"configured": True, "connected": False, "error": str(e)}
    app.state.source, app.state.cache, app.state.runtime, app.state.bus = source, cache, runtime, bus
    yield
    if hub_server:
        hub_server.should_exit = True
    for t in background[1:] if hub_server else background:
        t.cancel()
    await asyncio.gather(*background, return_exceptions=True)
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


@app.get("/accounts")
def accounts():
    """Read-only status of demo connections: MT5 agents and the Binance testnet account."""
    return app.state.store.snapshot()
