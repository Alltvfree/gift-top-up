"""Quote data-quality checks. Returns reason codes; empty list means accepted."""
from datetime import datetime
from typing import Optional

from .events import Quote

NONPOSITIVE_PRICE = "NONPOSITIVE_PRICE"
CROSSED_BOOK = "CROSSED_BOOK"
STALE_EVENT = "STALE_EVENT"
OUT_OF_ORDER_TIME = "OUT_OF_ORDER_TIME"
SEQUENCE_REGRESSION = "SEQUENCE_REGRESSION"


def check_quote(q: Quote, prev: Optional[Quote], max_age_ms: int) -> list[str]:
    reasons: list[str] = []
    if q.bid <= 0 or q.ask <= 0:
        reasons.append(NONPOSITIVE_PRICE)
    if q.ask < q.bid:
        reasons.append(CROSSED_BOOK)
    age_ms = (q.received_time_utc - q.event_time_utc).total_seconds() * 1000
    if age_ms > max_age_ms:
        reasons.append(STALE_EVENT)
    if prev is not None:
        if q.event_time_utc < prev.event_time_utc:
            reasons.append(OUT_OF_ORDER_TIME)
        if q.sequence is not None and prev.sequence is not None and q.sequence < prev.sequence:
            reasons.append(SEQUENCE_REGRESSION)
    return reasons
