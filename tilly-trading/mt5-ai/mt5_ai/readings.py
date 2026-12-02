"""An informational "readings" checklist (trend, support, momentum, EMA 50/200, RSI, session, price at level, 5-second move).

This is a DISPLAY, not a signal. Each reading is a plain fact about recent price. The "lean" is just how many readings
point the same way; it has no proven edge. Every reading is logged so `score_readings` can later check, against real ticks
and the spread you would pay, whether the lean beat zero. If it does not, remove it (set MT5_AI_READINGS=off).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pandas as pd

from .context import h1_trend

SESSIONS = ((0, 7, "Asia"), (7, 13, "London"), (13, 21, "New York"), (21, 24, "Late"))


def _rsi(c: pd.Series, n: int = 14) -> float:
    d = c.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(), (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    last_dn = dn.iloc[-1]
    if last_dn == 0:
        return 100.0 if up.iloc[-1] > 0 else 50.0
    return float(100 - 100 / (1 + up.iloc[-1] / last_dn))


def readings(*, h1: pd.DataFrame, m5: pd.DataFrame, price: float, server_hour: int, move_5s: float | None = None) -> dict:
    """Each entry: {"label", "value", "vote"} with vote +1 (up), -1 (down) or 0 (neutral/unknown)."""
    out: dict[str, dict] = {}
    t = h1_trend(h1)
    out["trend_1h"] = {"label": "Trend 1h", "value": t, "vote": {"up": 1, "down": -1}.get(t, 0)}

    if len(h1) >= 48:
        win = h1.iloc[-48:]
        lo, hi, rng = float(win["low"].min()), float(win["high"].max()), float(win["high"].max() - win["low"].min())
        near = rng > 0 and min(abs(price - lo), abs(hi - price)) < 0.05 * rng
        side = "support" if abs(price - lo) < abs(hi - price) else "resistance"
        out["support"] = {"label": "Support / resistance", "value": f"near {side}" if near else "mid-range", "vote": (1 if side == "support" else -1) if near else 0}
        out["at_level"] = {"label": "Price at level", "value": "yes" if near else "no", "vote": 0}
    else:
        out["support"] = {"label": "Support / resistance", "value": "unknown", "vote": 0}
        out["at_level"] = {"label": "Price at level", "value": "unknown", "vote": 0}

    if len(m5) >= 6:
        mv = float(m5["close"].iloc[-1] - m5["close"].iloc[-6])
        out["momentum"] = {"label": "Momentum (5 bars M5)", "value": f"{mv:+.2f}", "vote": 1 if mv > 0 else -1 if mv < 0 else 0}
    if len(h1) >= 200:
        e50, e200 = h1["close"].ewm(span=50, adjust=False).mean().iloc[-1], h1["close"].ewm(span=200, adjust=False).mean().iloc[-1]
        out["ema"] = {"label": "EMA 50/200", "value": "50 above 200" if e50 > e200 else "50 below 200" if e50 < e200 else "equal", "vote": 1 if e50 > e200 else -1 if e50 < e200 else 0}
    if len(m5) >= 30:
        r = _rsi(m5["close"])
        out["rsi"] = {"label": "RSI (M5)", "value": f"{r:.0f}", "vote": 1 if r < 30 else -1 if r > 70 else 0}
    name = next(n for a, b, n in SESSIONS if a <= server_hour < b)
    out["session"] = {"label": "Session", "value": name, "vote": 0}
    if move_5s is not None:
        out["move_5s"] = {"label": "Move over 5 sec", "value": f"{move_5s:+.2f}", "vote": 1 if move_5s > 0 else -1 if move_5s < 0 else 0}

    up, down = sum(1 for r in out.values() if r["vote"] > 0), sum(1 for r in out.values() if r["vote"] < 0)
    voters = sum(1 for r in out.values() if r["vote"] != 0)
    lean = "BUY" if up >= down + 2 else "SELL" if down >= up + 2 else "NONE"
    return {"items": out, "up": up, "down": down, "lean": lean, "read": len(out),
            "note": "Information only. The lean has no proven edge; /readings score checks it against real ticks."}


def format_readings(symbol: str, r: dict) -> str:
    lines = [f"Readings: {symbol}"] + [f"  {v['label']}: {v['value']}" + {1: "  (up)", -1: "  (down)", 0: ""}[v["vote"]] for v in r["items"].values()]
    lines.append(f"Votes up {r['up']} / down {r['down']} -> lean {r['lean']}. {r['note']}")
    return "\n".join(lines)


def log_reading(path: Path, symbol: str, price: float, bid: float, ask: float, r: dict, now: float | None = None) -> None:
    rec = {"ts": now if now is not None else time.time(), "symbol": symbol, "price": price, "bid": bid, "ask": ask, "lean": r["lean"],
           "up": r["up"], "down": r["down"]}
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")


def score_readings(path: Path, broker, horizons=(300, 900), now: float | None = None, min_n: int = 30) -> dict:
    """For each logged lean (BUY/SELL), the result after `h` seconds, entering at the logged ask/bid and leaving at the later bid/ask."""
    now = now if now is not None else time.time()
    recs = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                recs.append(json.loads(line))
            except ValueError:
                continue
    out = {}
    for h in horizons:
        res = []
        for x in recs:
            if x["lean"] == "NONE" or now - x["ts"] < h + 5:
                continue
            ticks = broker.ticks_since(x["symbol"], x["ts"] + h, 5)
            if not ticks:
                continue
            ex = ticks[0]
            res.append((ex["bid"] - x["ask"]) if x["lean"] == "BUY" else (x["bid"] - ex["ask"]))
        n = len(res)
        if n < min_n:
            out[h] = {"n": n, "verdict": f"NOT ENOUGH DATA (need {min_n}, have {n})"}
            continue
        mean = sum(res) / n
        sd = (sum((v - mean) ** 2 for v in res) / (n - 1)) ** 0.5
        z = mean / (sd / n ** 0.5) if sd else (0.0 if mean == 0 else float("inf") if mean > 0 else float("-inf"))
        out[h] = {"n": n, "mean_price": mean, "win_rate": sum(v > 0 for v in res) / n, "z": z,
                  "verdict": "POSITIVE after spread" if z >= 2.0 else "NO EDGE shown" if z > -2.0 else "LOSES after spread: remove it"}
    return out
