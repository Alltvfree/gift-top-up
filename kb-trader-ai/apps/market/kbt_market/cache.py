"""In-memory latest-quote state. Hot path: no I/O, no locks (single event loop)."""
import time
from collections import Counter
from typing import Callable, Optional

from .events import Quote
from .validate import check_quote


class QuoteCache:
    def __init__(self, max_age_ms: int = 2000, clock: Callable[[], float] = time.monotonic):
        self.max_age_ms = max_age_ms
        self._clock = clock
        self._latest: dict[tuple[str, str], Quote] = {}
        self._seen_at: dict[tuple[str, str], float] = {}
        self.accepted = 0
        self.rejected: Counter[str] = Counter()

    def update(self, q: Quote) -> list[str]:
        key = (q.venue, q.instrument_id)
        reasons = check_quote(q, self._latest.get(key), self.max_age_ms)
        if reasons:
            self.rejected.update(reasons)
            return reasons
        self._latest[key] = q
        self._seen_at[key] = self._clock()
        self.accepted += 1
        return []

    def latest(self, venue: str, instrument_id: str) -> Optional[Quote]:
        return self._latest.get((venue, instrument_id))

    def age_ms(self, venue: str, instrument_id: str) -> Optional[float]:
        t = self._seen_at.get((venue, instrument_id))
        return None if t is None else (self._clock() - t) * 1000

    def fresh(self, venue: str, instrument_id: str) -> Optional[Quote]:
        """Latest quote only if recent enough to trade on; otherwise None (fail closed)."""
        age = self.age_ms(venue, instrument_id)
        if age is None or age > self.max_age_ms:
            return None
        return self._latest[(venue, instrument_id)]

    def snapshot(self) -> list[dict]:
        out = []
        for (venue, inst), q in sorted(self._latest.items()):
            age = self.age_ms(venue, inst)
            out.append({
                "venue": venue, "instrument_id": inst,
                "bid": str(q.bid), "ask": str(q.ask), "spread": str(q.spread),
                "bid_size": None if q.bid_size is None else str(q.bid_size),
                "ask_size": None if q.ask_size is None else str(q.ask_size),
                "age_ms": round(age, 1), "fresh": age <= self.max_age_ms,
            })
        return out
