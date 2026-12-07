"""Small in-process login throttle.

Per-process only: fine for the single-API-container Phase 1 deployment. Move to Redis
before running more than one API replica.
"""
import time
from collections import defaultdict, deque
from threading import Lock

from app.config import settings

_failures: dict[str, deque[float]] = defaultdict(deque)
_lock = Lock()


def _prune(key: str, now: float) -> deque[float]:
    q = _failures[key]
    while q and now - q[0] > settings.login_window_seconds:
        q.popleft()
    return q


def is_blocked(key: str) -> bool:
    with _lock:
        return len(_prune(key, time.monotonic())) >= settings.login_max_failures


def record_failure(key: str) -> None:
    with _lock:
        now = time.monotonic()
        _prune(key, now).append(now)


def reset(key: str) -> None:
    with _lock:
        _failures.pop(key, None)


def clear_all() -> None:
    with _lock:
        _failures.clear()
