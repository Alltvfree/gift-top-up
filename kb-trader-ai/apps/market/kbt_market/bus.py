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

    @property
    def connected(self) -> bool:
        return bool(self._nc and self._nc.is_connected and self._js)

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

    async def publish(self, subject: str, payload: bytes) -> None:
        if not self.connected:
            raise ConnectionError("NATS not connected")
        await self._js.publish(subject, payload, timeout=1.0)

    async def close(self) -> None:
        if self._nc:
            await self._nc.drain()
