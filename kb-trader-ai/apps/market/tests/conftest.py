from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from kbt_market.events import Quote

FIXTURE = Path(__file__).parent / "fixtures" / "bookticker_session.jsonl"
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def mkquote(bid="100", ask="101", t=T0, rx=None, seq=None, inst="BTC/USDT") -> Quote:
    return Quote(event_time_utc=t, received_time_utc=rx or t, source="test", venue="x", instrument_id=inst,
                 bid=Decimal(bid), ask=Decimal(ask), sequence=seq)


@pytest.fixture
def frames():
    return FIXTURE.read_text().splitlines()
