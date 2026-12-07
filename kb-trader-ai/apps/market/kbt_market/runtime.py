"""Feed -> bounded queue -> normalise -> validate/cache -> publish.

The reader never blocks on processing: if the queue is full the OLDEST frame is dropped
and counted (stale quotes are worthless). Publishing runs on its own bounded queue, so bus slowness or failure never stops the cache updating.
"""
import asyncio
import logging
import time
from typing import AsyncIterator, Callable, Optional

from .bus import Bus
from .cache import QuoteCache
from .events import subject_for, utcnow
from .stats import LatencyTracker

log = logging.getLogger("kbt.runtime")


class MarketRuntime:
    def __init__(self, messages: Callable[[], AsyncIterator[str]], normalize: Callable, cache: QuoteCache,
                 bus: Bus, queue_size: int = 1000):
        self._messages, self._normalize, self.cache, self.bus = messages, normalize, cache, bus
        self._q: asyncio.Queue = asyncio.Queue(maxsize=queue_size)
        self._pubq: asyncio.Queue = asyncio.Queue(maxsize=10_000)
        self.publish_dropped = 0
        self.received = self.dropped = self.unparsed = self.publish_errors = self.published = 0
        self.latency = LatencyTracker()  # receive -> cached (+ serialised), ms
        self.last_frame_monotonic: Optional[float] = None
        self._tasks: list[asyncio.Task] = []

    async def _reader(self) -> None:
        async for raw in self._messages():
            self.received += 1
            self.last_frame_monotonic = time.monotonic()
            if self._q.full():
                self._q.get_nowait()
                self.dropped += 1
            self._q.put_nowait((utcnow(), time.perf_counter(), raw))

    def ingest(self, q, t0: float | None = None) -> list[str]:
        """Validate -> cache -> queue for publishing. Returns rejection reasons (empty = accepted)."""
        t0 = time.perf_counter() if t0 is None else t0
        reasons = self.cache.update(q)
        if reasons:
            return reasons
        self.latency.add((time.perf_counter() - t0) * 1000)  # receive -> cached; the cache is the hot path
        if self._pubq.full():
            self._pubq.get_nowait()
            self.publish_dropped += 1
        self._pubq.put_nowait((subject_for(q), q.model_dump_json().encode()))
        return []

    async def process_one(self) -> None:
        received_at, t0, raw = await self._q.get()
        q = self._normalize(raw, received_at)
        if q is None:
            self.unparsed += 1
            return
        self.ingest(q, t0)

    async def _publisher(self) -> None:
        """Persistence is asynchronous: a slow or down bus can never delay price updates."""
        while True:
            subject, payload = await self._pubq.get()
            try:
                await self.bus.publish(subject, payload)
                self.published += 1
            except Exception as e:
                self.publish_errors += 1
                if self.publish_errors % 1000 == 1:
                    log.warning("publish failed (%d so far): %s", self.publish_errors, e)

    async def _processor(self) -> None:
        while True:
            await self.process_one()

    def start(self) -> None:
        self._tasks = [asyncio.create_task(self._reader(), name="reader"),
                       asyncio.create_task(self._processor(), name="processor"),
                       asyncio.create_task(self._publisher(), name="publisher")]

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def stats(self) -> dict:
        return {
            "received": self.received, "published": self.published, "dropped_stale": self.dropped,
            "unparsed": self.unparsed, "publish_errors": self.publish_errors,
            "accepted": self.cache.accepted, "rejected": dict(self.cache.rejected),
            "queue_depth": self._q.qsize(),
            "publish_dropped": self.publish_dropped, "publish_queue_depth": self._pubq.qsize(), "receive_to_cache_latency": self.latency.summary(),
        }
