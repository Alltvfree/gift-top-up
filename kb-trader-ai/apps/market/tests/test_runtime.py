import asyncio

from kbt_market.binance import normalize
from kbt_market.bus import MemoryBus
from kbt_market.cache import QuoteCache
from kbt_market.runtime import MarketRuntime


def make(frames, bus=None, queue_size=1000):
    async def source():
        for f in frames:
            yield f

    return MarketRuntime(source, normalize, QuoteCache(), bus or MemoryBus(), queue_size)


async def drain(rt):
    rt.start()
    await asyncio.sleep(0.05)
    await rt.stop()


async def test_pipeline_publishes_only_accepted_quotes(frames):
    bus = MemoryBus()
    rt = make(frames, bus)
    await drain(rt)
    s = rt.stats()
    assert s["received"] == 8 and s["accepted"] == 3 and s["published"] == 3 and s["unparsed"] == 2
    assert [m[0] for m in bus.messages] == ["md.quote.binance.BTC-USDT", "md.quote.binance.ETH-USDT",
                                           "md.quote.binance.BTC-USDT"]
    assert s["receive_to_cache_latency"]["count"] == 3


class BrokenBus:
    connected = False

    async def publish(self, subject, payload):
        raise ConnectionError("down")


async def test_bus_outage_does_not_stop_cache(frames):
    rt = make(frames, BrokenBus())
    await drain(rt)
    s = rt.stats()
    assert s["accepted"] == 3 and s["publish_errors"] == 3 and s["published"] == 0
    assert rt.cache.latest("binance", "BTC/USDT") is not None


async def test_full_queue_drops_oldest_not_newest():
    frames = [f'{{"data":{{"u":{i},"s":"BTCUSDT","b":"{100 + i}","a":"{101 + i}"}}}}' for i in range(10)]

    async def source():
        for f in frames:
            yield f

    rt = MarketRuntime(source, normalize, QuoteCache(), MemoryBus(), queue_size=3)
    rt._tasks = [asyncio.create_task(rt._reader())]  # reader only: processor is "slow"
    await asyncio.sleep(0.05)
    assert rt.dropped == 7 and rt.stats()["queue_depth"] == 3
    for _ in range(3):
        await rt.process_one()
    assert rt.cache.latest("binance", "BTC/USDT").sequence == 9  # newest survived
    await rt.stop()
