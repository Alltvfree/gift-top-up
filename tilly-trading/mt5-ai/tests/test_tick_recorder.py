"""Tick recorder: read-only, dedupes, logs data problems, survives write failures, honest depth, honest report."""
import random
import sqlite3

import pytest

from fake_mt5 import FakeMT5
from mt5_ai.broker import Mt5Broker
from mt5_ai.config import Settings
from mt5_ai.service import Mt5Service
from mt5_ai.telegram_bot import BotHandler
from mt5_ai.tick_recorder import TickRecorder, TickStore, scalp_reality, tick_window_stats

T0 = 1_700_000_000_000


def tk(i, bid=100.0, ask=100.2):
    return (T0 + i * 100, bid, ask, 0.0, 1, 0)


@pytest.fixture
def rig(tmp_path):
    mt5 = FakeMT5()
    store = TickStore(tmp_path / "t.sqlite")
    rec = TickRecorder(Mt5Broker(mt5), store, ["XAUUSD"], clock=lambda: T0 / 1000 + 30)
    return mt5, store, rec


def test_records_and_dedupes(rig):
    mt5, store, rec = rig
    mt5.tick_log = [tk(i) for i in range(50)]
    assert rec.poll_once()["XAUUSD"] == 50
    rec.poll_once()
    assert store.count("XAUUSD") == 50


def test_logs_bad_quotes_out_of_order_and_gaps(rig):
    mt5, store, rec = rig
    mt5.tick_log = [tk(0), tk(1), tk(2, bid=0.0), tk(3, bid=101.0, ask=100.0), tk(100), tk(60)]
    rec.poll_once()
    ev = store.event_counts("XAUUSD")
    assert ev["bad_quote"] == 2 and ev["gap"] == 1 and ev["out_of_order"] == 1
    assert store.count("XAUUSD") == 3


def test_write_failure_is_buffered_then_recovered(rig, monkeypatch):
    mt5, store, rec = rig
    mt5.tick_log = [tk(i) for i in range(10)]
    real = store.insert_ticks

    def boom(*a, **k):
        raise sqlite3.OperationalError("disk")
    monkeypatch.setattr(store, "insert_ticks", boom)
    rec.poll_once()
    assert rec.last_error == "OperationalError" and rec.status()["symbols"]["XAUUSD"]["buffered"] == 10
    monkeypatch.setattr(store, "insert_ticks", real)
    rec.poll_once()
    assert store.count("XAUUSD") == 10


def test_depth_is_unavailable_unless_broker_gives_it(rig):
    mt5, store, rec = rig
    mt5.tick_log = [tk(0)]
    rec.poll_once()
    assert rec.status()["symbols"]["XAUUSD"]["depth"] == "unavailable" and store.depth_rows("XAUUSD") == 0

    class L:
        type, price, volume = 1, 100.0, 5.0
    mt5.book_levels = [L()]
    rec.poll_once()
    assert rec.status()["symbols"]["XAUUSD"]["depth"] == "recording" and store.depth_rows("XAUUSD") == 1


def test_recorder_never_sends_orders(rig):
    mt5, _, rec = rig
    mt5.tick_log = [tk(i) for i in range(20)]
    rec.poll_once()
    rec.status()
    assert not mt5.sent


def test_stale_feed_is_flagged(rig):
    mt5, _, rec = rig
    now = [T0 / 1000]
    rec._clock = lambda: now[0]
    mt5.tick_log = [tk(0)]
    rec.poll_once()
    now[0] += 60
    assert rec.status()["symbols"]["XAUUSD"]["stale"]


def test_window_stats():
    s = tick_window_stats([tk(i)[:3] for i in range(11)])
    assert s["ticks"] == 11 and s["ticks_per_second"] == pytest.approx(11 / 1.0) and s["spread_median"] == pytest.approx(0.2)


def _walk(n, seed, spread=0.2, drift=0.0):
    rnd, mid, rows = random.Random(seed), 100.0, []
    for i in range(n):
        mid += rnd.gauss(drift, 0.05)
        rows.append((T0 + i * 200, mid - spread / 2, mid + spread / 2))
    return rows


def test_random_walk_has_no_edge_after_spread():
    r = scalp_reality(_walk(20000, 1))
    assert r["verdict"].startswith("NO EDGE") and r["rows"]
    assert all(x["mean_price"] < 0.05 for x in r["rows"] if "z" in x)   # the spread eats it


def test_planted_momentum_is_found():
    rnd, mid, rows, dirn = random.Random(3), 100.0, [], 1
    for i in range(30000):
        if i % 40 == 0:
            dirn = rnd.choice((-1, 1))                       # trends that persist for 8 seconds
        mid += dirn * 0.04 + rnd.gauss(0, 0.01)
        rows.append((T0 + i * 200, mid - 0.01, mid + 0.01))
    assert scalp_reality(rows)["verdict"].startswith("CANDIDATE")


def test_too_little_data_is_said_plainly():
    assert scalp_reality([tk(i)[:3] for i in range(10)])["verdict"] == "NOT ENOUGH DATA"


def test_bot_record_commands(tmp_path):
    mt5 = FakeMT5()
    svc = Mt5Service(Mt5Broker(mt5), Settings(state_dir=tmp_path))
    mt5.tick_log = [tk(i) for i in range(300)]
    rec = TickRecorder(svc.broker, TickStore(tmp_path / "t.sqlite"), ["XAUUSD"], clock=lambda: T0 / 1000 + 30)
    b = BotHandler(svc, {1}, symbol="XAUUSD", recorder=rec)
    assert "not set up" in BotHandler(svc, {1}, symbol="XAUUSD").handle(1, "/record")
    assert "stopped" in b.handle(1, "/record status")
    rec.poll_once()
    assert "300 ticks" in b.handle(1, "/record status")
    assert "Scalp reality" in b.handle(1, "/record report")
    assert not mt5.sent
