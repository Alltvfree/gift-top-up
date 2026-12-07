import json
from datetime import timedelta
from decimal import Decimal

from kbt_market import validate as v
from kbt_market.binance import canonical, normalize
from kbt_market.cache import QuoteCache
from kbt_market.events import Quote, subject_for
from kbt_market.stats import LatencyTracker
from tests.conftest import T0, mkquote


def test_canonical_symbols():
    assert canonical("BTCUSDT") == "BTC/USDT" and canonical("ethusdt") == "ETH/USDT" and canonical("XYZ") == "XYZ"


def test_normalize_is_decimal_safe_and_roundtrips(frames):
    q = normalize(frames[0], T0)
    assert q.instrument_id == "BTC/USDT" and q.bid == Decimal("97000.10") and q.sequence == 400900217
    wire = json.loads(q.model_dump_json())
    assert wire["bid"] == "97000.10" and wire["schema_version"] == 1  # string, not float
    assert Quote.model_validate_json(q.model_dump_json()) == q


def test_normalize_rejects_non_quotes(frames):
    assert normalize(frames[5], T0) is None and normalize(frames[6], T0) is None
    assert normalize('{"data":{"s":"BTCUSDT","b":"abc","a":"1"}}', T0) is None


def test_subject_has_no_illegal_chars():
    assert subject_for(mkquote()) == "md.quote.x.BTC-USDT"


def test_validation_reasons():
    assert v.check_quote(mkquote(), None, 2000) == []
    assert v.NONPOSITIVE_PRICE in v.check_quote(mkquote(bid="0"), None, 2000)
    assert v.CROSSED_BOOK in v.check_quote(mkquote(bid="102", ask="101"), None, 2000)
    assert v.check_quote(mkquote(bid="100", ask="100"), None, 2000) == []  # locked is allowed
    stale = mkquote(rx=T0 + timedelta(seconds=5))
    assert v.STALE_EVENT in v.check_quote(stale, None, 2000)
    prev = mkquote(t=T0, seq=10)
    assert v.OUT_OF_ORDER_TIME in v.check_quote(mkquote(t=T0 - timedelta(seconds=1), seq=11), prev, 2000)
    assert v.SEQUENCE_REGRESSION in v.check_quote(mkquote(t=T0, seq=9), prev, 2000)


def test_cache_freshness_fails_closed():
    now = [0.0]
    c = QuoteCache(max_age_ms=2000, clock=lambda: now[0])
    assert c.fresh("x", "BTC/USDT") is None  # never seen
    assert c.update(mkquote()) == []
    assert c.fresh("x", "BTC/USDT") is not None
    now[0] = 2.5
    assert c.fresh("x", "BTC/USDT") is None and c.latest("x", "BTC/USDT") is not None
    assert c.snapshot()[0]["fresh"] is False


def test_cache_keeps_last_good_quote_on_rejection():
    c = QuoteCache()
    c.update(mkquote(bid="100", ask="101", seq=5))
    assert c.update(mkquote(bid="105", ask="104", seq=6)) == [v.CROSSED_BOOK]
    assert c.latest("x", "BTC/USDT").bid == Decimal("100") and c.rejected[v.CROSSED_BOOK] == 1


def test_replay_is_deterministic(frames):
    def run():
        c = QuoteCache()
        for f in frames:
            q = normalize(f, T0)
            if q:
                c.update(q)
        return c.accepted, dict(c.rejected), c.snapshot()

    a, b = run(), run()
    strip = lambda r: (r[0], r[1], [{k: x[k] for k in ("instrument_id", "bid", "ask")} for x in r[2]])
    assert strip(a) == strip(b)
    assert a[0] == 3  # btc 217, eth 9001, btc 230 accepted
    # seq regression (100<230), crossed book (97001.50 > 97001.00), nonpositive bid
    assert a[1] == {v.SEQUENCE_REGRESSION: 1, v.CROSSED_BOOK: 1, v.NONPOSITIVE_PRICE: 1}


def test_latency_percentiles():
    t = LatencyTracker()
    for i in range(1, 101):
        t.add(float(i))
    s = t.summary()
    assert s["p50_ms"] == 50 and s["p95_ms"] == 95 and s["p99_ms"] == 99 and LatencyTracker().summary() == {"count": 0}
