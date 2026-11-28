"""Read-only tick recorder, health checks and a "scalp reality" report (Phase 1 of the fast-scalper design).

It records the broker's real ticks (millisecond time, bid, ask) into a local SQLite file, notes every data problem it
sees (gaps, stale feed, out-of-order ticks, bad quotes, write failures), and answers one question with real data:

    Does price move enough, within seconds, to beat the spread you actually pay?

It NEVER places, modifies or closes anything: it only calls the broker's read-only tick and depth methods.
Depth (market book) is recorded only if the broker really provides it; otherwise it is reported as unavailable.
"""
from __future__ import annotations

import bisect
import math
import sqlite3
import threading
import time
from pathlib import Path

GAP_SECONDS = 5.0           # a silence longer than this inside an open market is logged
STALE_SECONDS = 15.0        # no new tick for this long = feed looks stale
MAX_BUFFER = 50_000         # ticks held in memory if the database cannot be written
HORIZONS = (2, 5, 10, 20, 30)
LOOKBACK_S = 3.0
Z_CRIT = 2.81               # ~two-sided 0.5%: 5 horizons x 2 rules are tried, so the bar is raised


class TickStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(
            """CREATE TABLE IF NOT EXISTS ticks(symbol TEXT, time_msc INTEGER, bid REAL, ask REAL, last REAL, volume INTEGER,
                   flags INTEGER, PRIMARY KEY(symbol, time_msc, bid, ask));
               CREATE TABLE IF NOT EXISTS events(ts INTEGER, symbol TEXT, kind TEXT, detail TEXT);
               CREATE TABLE IF NOT EXISTS depth(symbol TEXT, ts_msc INTEGER, side INTEGER, price REAL, volume REAL);""")
        self.db.commit()

    def insert_ticks(self, symbol: str, rows: list[dict]) -> int:
        with self._lock:
            before = self.db.total_changes
            self.db.executemany("INSERT OR IGNORE INTO ticks VALUES(?,?,?,?,?,?,?)",
                                [(symbol, r["time_msc"], r["bid"], r["ask"], r["last"], r["volume"], r["flags"]) for r in rows])
            self.db.commit()
            return self.db.total_changes - before

    def add_event(self, symbol: str, kind: str, detail: str = "") -> None:
        with self._lock:
            self.db.execute("INSERT INTO events VALUES(?,?,?,?)", (int(time.time()), symbol, kind, detail[:200]))
            self.db.commit()

    def add_depth(self, symbol: str, ts_msc: int, levels: list[dict]) -> None:
        with self._lock:
            self.db.executemany("INSERT INTO depth VALUES(?,?,?,?,?)", [(symbol, ts_msc, l["type"], l["price"], l["volume"]) for l in levels])
            self.db.commit()

    def last_msc(self, symbol: str) -> int | None:
        with self._lock:
            r = self.db.execute("SELECT MAX(time_msc) FROM ticks WHERE symbol=?", (symbol,)).fetchone()
        return r[0]

    def window(self, symbol: str, since_msc: int = 0, until_msc: int | None = None) -> list[tuple]:
        with self._lock:
            return self.db.execute("SELECT time_msc,bid,ask FROM ticks WHERE symbol=? AND time_msc>=? AND time_msc<=? ORDER BY time_msc",
                                   (symbol, since_msc, until_msc if until_msc is not None else 2**62)).fetchall()

    def count(self, symbol: str) -> int:
        with self._lock:
            return self.db.execute("SELECT COUNT(*) FROM ticks WHERE symbol=?", (symbol,)).fetchone()[0]

    def event_counts(self, symbol: str | None = None) -> dict[str, int]:
        with self._lock:
            q, a = ("SELECT kind,COUNT(*) FROM events WHERE symbol=? GROUP BY kind", (symbol,)) if symbol else ("SELECT kind,COUNT(*) FROM events GROUP BY kind", ())
            return dict(self.db.execute(q, a).fetchall())

    def depth_rows(self, symbol: str) -> int:
        with self._lock:
            return self.db.execute("SELECT COUNT(*) FROM depth WHERE symbol=?", (symbol,)).fetchone()[0]

    def prune(self, keep_days: int, now: float | None = None) -> int:
        cutoff = int(((now if now is not None else time.time()) - keep_days * 86400) * 1000)
        with self._lock:
            n = self.db.execute("DELETE FROM ticks WHERE time_msc<?", (cutoff,)).rowcount
            self.db.execute("DELETE FROM depth WHERE ts_msc<?", (cutoff,))
            self.db.commit()
            return n


def _valid(r: dict) -> bool:
    b, a = r["bid"], r["ask"]
    return all(math.isfinite(x) for x in (b, a)) and b > 0 and a > 0 and a >= b


class TickRecorder:
    """Polls ticks for each symbol. `poll_once()` is the whole logic; `start()` just calls it on a timer."""

    def __init__(self, broker, store: TickStore, symbols: list[str], interval: float = 1.0, depth: bool = True, clock=time.time):
        self.broker, self.store, self.symbols = broker, store, [s for s in symbols if s]
        self.interval, self.want_depth, self._clock = interval, depth, clock
        self._buffer: dict[str, list[dict]] = {s: [] for s in self.symbols}
        self._last: dict[str, int] = {}
        self.depth_state: dict[str, str] = {s: "unknown" for s in self.symbols}
        self.last_error: str | None = None
        self.last_tick_wall: dict[str, float] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def poll_once(self) -> dict[str, int]:
        saved: dict[str, int] = {}
        for sym in self.symbols:
            saved[sym] = self._poll_symbol(sym)
        return saved

    def _poll_symbol(self, sym: str) -> int:
        last = self._last.get(sym) or self.store.last_msc(sym)
        since = (last / 1000.0) if last else (self._clock() - 60)
        try:
            rows = self.broker.ticks_since(sym, since)
        except Exception as exc:  # noqa: BLE001 - the recorder must never crash the bot
            self.last_error = type(exc).__name__
            self.store.add_event(sym, "read_error", type(exc).__name__)
            return 0
        good: list[dict] = []
        prev = last
        for r in rows:
            if not _valid(r):
                self.store.add_event(sym, "bad_quote", f"bid={r['bid']} ask={r['ask']}")
                continue
            if prev is not None and r["time_msc"] < prev:
                self.store.add_event(sym, "out_of_order", str(r["time_msc"]))
                continue
            if prev is not None and (r["time_msc"] - prev) / 1000.0 > GAP_SECONDS:
                self.store.add_event(sym, "gap", f"{(r['time_msc'] - prev) / 1000.0:.1f}s")
            good.append(r)
            prev = r["time_msc"]
        if good:
            self.last_tick_wall[sym] = self._clock()
            last = max(last or 0, good[-1]["time_msc"])
            self._last[sym] = last
        buf = self._buffer[sym] + good
        try:
            n = self.store.insert_ticks(sym, buf) if buf else 0
            self._buffer[sym] = []
        except sqlite3.Error as exc:
            self.last_error = type(exc).__name__
            self._buffer[sym] = buf[-MAX_BUFFER:]
            try:
                self.store.add_event(sym, "write_error", type(exc).__name__)
            except sqlite3.Error:
                pass
            return 0
        if self.want_depth:
            self._sample_depth(sym, good[-1]["time_msc"] if good else int(self._clock() * 1000))
        return n

    def _sample_depth(self, sym: str, ts_msc: int) -> None:
        try:
            book = self.broker.depth(sym)
        except Exception as exc:  # noqa: BLE001
            self.depth_state[sym] = f"error:{type(exc).__name__}"
            return
        if not book:
            self.depth_state[sym] = "unavailable"
            return
        self.depth_state[sym] = "recording"
        try:
            self.store.add_depth(sym, ts_msc, book)
        except sqlite3.Error:
            self.store.add_event(sym, "write_error", "depth")

    # ------------------------------------------------------------------ control
    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="mt5-ai-tick-recorder", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.poll_once()
            self._stop.wait(self.interval)

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive() and not self._stop.is_set())

    def status(self) -> dict:
        now = self._clock()
        out = {"running": self.running, "db": self.store.path, "last_error": self.last_error, "symbols": {}}
        for s in self.symbols:
            seen = self.last_tick_wall.get(s)
            age = None if seen is None else now - seen
            out["symbols"][s] = {"ticks": self.store.count(s), "buffered": len(self._buffer[s]),
                                 "seconds_since_tick": age, "stale": age is not None and age > STALE_SECONDS,
                                 "depth": self.depth_state[s], "events": self.store.event_counts(s)}
        return out


# --------------------------------------------------------------------------- analysis
def tick_window_stats(rows: list[tuple]) -> dict:
    """rows = (time_msc, bid, ask). Tick rate, spread and movement over the window."""
    if len(rows) < 2:
        return {"ticks": len(rows)}
    secs = max((rows[-1][0] - rows[0][0]) / 1000.0, 1e-9)
    spreads = sorted(a - b for _, b, a in rows)
    mids = [(b + a) / 2 for _, b, a in rows]
    return {"ticks": len(rows), "seconds": secs, "ticks_per_second": len(rows) / secs,
            "spread_median": spreads[len(spreads) // 2], "spread_p95": spreads[int(len(spreads) * 0.95)],
            "range": max(mids) - min(mids), "net_move": mids[-1] - mids[0]}


def _wilson(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def scalp_reality(rows: list[tuple], horizons=HORIZONS, lookback: float = LOOKBACK_S) -> dict:
    """What would a buy-at-ask / sell-at-bid round trip really have returned after `h` seconds?

    Two rules are scored: FOLLOW the last `lookback` seconds of movement, or FADE it. Samples never overlap. Every result is
    net of the spread actually paid (enter at ask, leave at bid, or the reverse). Mid-price results are never used.
    """
    if len(rows) < 100:
        return {"verdict": "NOT ENOUGH DATA", "ticks": len(rows), "rows": []}
    times = [r[0] for r in rows]
    spreads = sorted(a - b for _, b, a in rows)
    med = spreads[len(spreads) // 2] or 1e-9
    out = []
    for h in horizons:
        for rule in ("follow", "fade"):
            res: list[float] = []
            i, step = bisect.bisect_left(times, times[0] + int(lookback * 1000)), 0
            while i < len(rows):
                t, bid, ask = rows[i]
                j0 = bisect.bisect_right(times, t - int(lookback * 1000)) - 1
                end = bisect.bisect_right(times, t + h * 1000) - 1
                if end <= i or j0 < 0 or times[end] < t + h * 1000 - 1500:
                    i = max(i + 1, end)
                    continue
                move = (bid + ask) / 2 - (rows[j0][1] + rows[j0][2]) / 2
                if move != 0:
                    d = (1 if move > 0 else -1) * (1 if rule == "follow" else -1)
                    xb, xa = rows[end][1], rows[end][2]
                    res.append((xb - ask) if d > 0 else (bid - xa))
                i = bisect.bisect_left(times, times[end] + int(lookback * 1000))
            n = len(res)
            if n < 30:
                out.append({"horizon_s": h, "rule": rule, "n": n, "note": "too few samples"})
                continue
            mean = sum(res) / n
            sd = math.sqrt(sum((x - mean) ** 2 for x in res) / (n - 1))
            se = sd / math.sqrt(n)
            wins = sum(1 for x in res if x > 0)
            lo, hi = _wilson(wins, n)
            out.append({"horizon_s": h, "rule": rule, "n": n, "mean_price": mean, "mean_spreads": mean / med, "se": se,
                        "z": mean / se if se else 0.0, "win_rate": wins / n, "win_ci": (lo, hi)})
    scored = [r for r in out if "z" in r]
    best = max(scored, key=lambda r: r["z"], default=None)
    if not scored:
        verdict = "NOT ENOUGH DATA"
    elif best["z"] >= Z_CRIT and best["mean_price"] > 0:
        verdict = (f"CANDIDATE: {best['rule']} at {best['horizon_s']}s is positive after spread (z={best['z']:.1f}). "
                   "Re-check on a different day, with order-send delay and slippage, before believing it.")
    else:
        verdict = "NO EDGE: after paying the spread, no horizon or rule beat zero by a convincing margin."
    return {"verdict": verdict, "ticks": len(rows), "median_spread": med, "rows": out}


def format_report(stats: dict, reality: dict, symbol: str) -> str:
    lines = [f"Scalp reality: {symbol}"]
    if "ticks_per_second" in stats:
        lines.append(f"{stats['ticks']} ticks over {stats['seconds'] / 60:.1f} min ({stats['ticks_per_second']:.1f}/s). "
                     f"Spread median {stats['spread_median']:.3f}, 95th pct {stats['spread_p95']:.3f}.")
    for r in reality.get("rows", []):
        if "z" in r:
            lines.append(f"{r['rule']:>6} {r['horizon_s']:>2}s  n={r['n']:<5} avg {r['mean_spreads']:+.2f} spreads  "
                         f"win {r['win_rate'] * 100:.0f}%  z={r['z']:+.1f}")
    lines.append(reality["verdict"])
    return "\n".join(lines)
