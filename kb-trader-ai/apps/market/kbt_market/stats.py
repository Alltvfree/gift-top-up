import math
from collections import deque


class LatencyTracker:
    """Bounded sample window with percentile reporting (milliseconds)."""

    def __init__(self, maxlen: int = 5000):
        self._s: deque[float] = deque(maxlen=maxlen)

    def add(self, ms: float) -> None:
        self._s.append(ms)

    def summary(self) -> dict:
        if not self._s:
            return {"count": 0}
        s = sorted(self._s)

        def pct(p: float) -> float:
            return round(s[max(0, math.ceil(p / 100 * len(s)) - 1)], 4)

        return {"count": len(s), "p50_ms": pct(50), "p95_ms": pct(95), "p99_ms": pct(99), "max_ms": round(s[-1], 4)}
