"""Readings checklist: facts only, logged, scored honestly, never touches orders."""
import numpy as np
import pandas as pd

from fake_mt5 import FakeMT5
from mt5_ai.broker import Mt5Broker
from mt5_ai.config import Settings
from mt5_ai.readings import format_readings, log_reading, readings, score_readings
from mt5_ai.service import Mt5Service
from mt5_ai.telegram_bot import BotHandler


def bars(n, slope):
    c = 100 + slope * np.arange(n) + np.sin(np.arange(n))
    return pd.DataFrame({"open": c, "high": c + 1, "low": c - 1, "close": c})


def test_uptrend_gives_up_votes_and_buy_lean():
    r = readings(h1=bars(260, 0.3), m5=bars(60, 0.3), price=170.0, server_hour=9, move_5s=0.2)
    assert r["items"]["trend_1h"]["value"] == "up" and r["items"]["ema"]["vote"] == 1
    assert r["lean"] == "BUY" and r["items"]["session"]["value"] == "London"


def test_mixed_readings_give_no_lean():
    flat = pd.DataFrame({"open": [100.0] * 260, "high": [101.0] * 260, "low": [99.0] * 260, "close": [100.0] * 260})
    r = readings(h1=flat, m5=flat.iloc[:60], price=100.0, server_hour=3)
    assert r["lean"] == "NONE"


def test_short_history_is_unknown_not_invented():
    r = readings(h1=bars(10, 0.1), m5=bars(10, 0.1), price=100.0, server_hour=3)
    assert r["items"]["trend_1h"]["value"] == "unknown" and "ema" not in r["items"] and "rsi" not in r["items"]


def test_service_and_bot_command_log_and_never_trade(tmp_path):
    mt5 = FakeMT5()
    svc = Mt5Service(Mt5Broker(mt5), Settings(state_dir=tmp_path))
    b = BotHandler(svc, {1}, symbol="XAUUSD")
    out = b.handle(1, "/readings")
    assert "Readings: XAUUSD" in out and "lean" in out and "Information only" in out
    assert (tmp_path / "readings.jsonl").read_text().count("\n") == 1 and not mt5.sent


def test_scoring_needs_data_then_is_net_of_spread(tmp_path):
    p = tmp_path / "r.jsonl"
    mt5 = FakeMT5()
    broker = Mt5Broker(mt5)
    t0 = 1_700_000_000
    r = {"lean": "BUY", "up": 4, "down": 1}
    for i in range(40):
        log_reading(p, "XAUUSD", 100.1, 100.0, 100.2, r, now=t0 + i)
        mt5.tick_log.append(((t0 + i + 300) * 1000, 100.05, 100.25, 0.0, 1, 0))   # price barely moves: the spread loses
    assert "NOT ENOUGH" in score_readings(p, broker, now=t0 + 9999, min_n=100)[300]["verdict"]
    sc = score_readings(p, broker, now=t0 + 9999)[300]
    assert sc["n"] == 40 and sc["mean_price"] < 0 and "LOSES" in sc["verdict"]


def test_off_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("MT5_AI_READINGS", "off")
    svc = Mt5Service(Mt5Broker(FakeMT5()), Settings(state_dir=tmp_path))
    assert "switched off" in BotHandler(svc, {1}, symbol="XAUUSD").handle(1, "/readings")


def test_ai_comment_is_attached_and_cannot_trade(tmp_path):
    mt5 = FakeMT5()
    svc = Mt5Service(Mt5Broker(mt5), Settings(state_dir=tmp_path))
    seen = []
    b = BotHandler(svc, {1}, symbol="XAUUSD", llm=lambda s, u: seen.append(s) or "Trend and EMA agree. Not a prediction.")
    out = b.handle(1, "/readings ai")
    assert "AI comment:" in out and "Not a prediction" in out and "Never propose a trade" in seen[0] and not mt5.sent


def test_bestshot_makes_a_ticket_through_the_risk_rules_and_never_places(tmp_path):
    mt5 = FakeMT5()
    svc = Mt5Service(Mt5Broker(mt5), Settings(state_dir=tmp_path, max_trades_per_day=50, max_open_positions=50))
    seen = []
    reply = "Trend and momentum agree. Wrong if 4990 breaks. No proven edge; best guess.\nPLAN BUY XAUUSD SL 4990 TP 5030 TAGS source:bestshot"
    b = BotHandler(svc, {1}, symbol="XAUUSD", llm=lambda s, u: seen.append(u) or reply)
    out = b.handle(1, "/bestshot")
    assert "Best guess" in out or "best guess" in out
    assert "readings" in seen[0] and "m15_candles_oldest_first" in seen[0] and not mt5.sent   # a ticket is waiting, nothing placed


def test_bestshot_no_trade_and_no_ai(tmp_path):
    mt5 = FakeMT5()
    svc = Mt5Service(Mt5Broker(mt5), Settings(state_dir=tmp_path))
    assert "needs AI chat" in BotHandler(svc, {1}, symbol="XAUUSD").handle(1, "/bestshot")
    b = BotHandler(svc, {1}, symbol="XAUUSD", llm=lambda s, u: "NO TRADE: trend and level conflict.")
    assert b.handle(1, "/bestshot").startswith("NO TRADE") and not mt5.sent
