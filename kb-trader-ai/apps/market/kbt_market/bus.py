import asyncio
import logging
from typing import Optional, Protocol

log = logging.getLogger("kbt.bus")


class Bus(Protocol):
    connected: bool

    async def publish(self, subject: str, payload: bytes) -> None: ...


class MemoryBus:
    """Test double / replay sink."""

    def __init__(self):
        self.connected = True
        self.messages: list[tuple[str, bytes]] = []

    async def publish(self, subject: str, payload: bytes) -> None:
        self.messages.append((subject, payload))


class NatsBus:
    """NATS JetStream publisher. Durable, replayable stream; bounded by age and size."""

    STREAM = "MARKET"

    def __init__(self, url: str, max_age_s: int = 3600, max_bytes: int = 512 * 1024 * 1024):
        self.url, self.max_age_s, self.max_bytes = url, max_age_s, max_bytes
        self._nc = None
        self._js = None
        self._ready = False

    @property
    def connected(self) -> bool:
        return bool(self._ready and self._nc and self._nc.is_connected)

    async def run_until_ready(self) -> None:
        """Keep trying until NATS is reachable and the stream exists (NATS may start after us)."""
        delay = 1.0
        while not self._ready:
            try:
                await self.start()
            except Exception as e:
                log.warning("NATS not ready (%s); retrying in %.0fs", e, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 15.0)

    async def start(self) -> None:
        import nats
        from nats.js.api import DiscardPolicy, RetentionPolicy, StorageType, StreamConfig

        self._nc = await nats.connect(
            self.url, name="kbt-market", max_reconnect_attempts=-1, reconnect_time_wait=1,
            connect_timeout=5,
        )
        self._js = self._nc.jetstream()
        cfg = StreamConfig(
            name=self.STREAM, subjects=["md.>"], storage=StorageType.FILE,
            retention=RetentionPolicy.LIMITS, discard=DiscardPolicy.OLD,
            max_age=self.max_age_s, max_bytes=self.max_bytes,
        )
        try:
            await self._js.add_stream(cfg)
        except Exception:
            await self._js.update_stream(cfg)
        self._ready = True

    async def publish(self, subject: str, payload: bytes) -> None:
        if not self.connected:
            raise ConnectionError("NATS not connected")
        # Plain publish: the MARKET stream captures every md.> subject on the server, so messages are
        # still persisted, but we never wait for a per-message disk acknowledgement (that capped
        # throughput at ~1/fsync-latency and made the feed fall behind).
        await self._nc.publish(subject, payload)

    async def close(self) -> None:
        if self._nc:
            await self._nc.drain()
