"""`python -m mt5_ai.doctor`: a read-only health check for a fresh machine. Places nothing, changes nothing, prints no secrets.

Checks: the MetaTrader5 package, the terminal connection, account type (DEMO / REAL), whether the terminal allows algo
trading, your gold and Bitcoin symbols, and whether prices are fresh.
"""
from __future__ import annotations

import os
import sys
import time

CANDIDATES = ("XAUUSDm", "XAUUSD", "BTCUSDm", "BTCUSD")


def run_checks(mt5, now: float | None = None) -> list[tuple[str, str]]:
    """Returns (status, message) pairs; status is OK, WARN or FAIL."""
    out: list[tuple[str, str]] = []
    path = os.environ.get("MT5_AI_TERMINAL_PATH") or None
    if not (mt5.initialize(path=path) if path else mt5.initialize()):
        return [("FAIL", f"Could not connect to the MT5 terminal ({mt5.last_error()}). Open MetaTrader 5, log in to your account, then run this again.")]
    out.append(("OK", "Connected to the MT5 terminal."))
    a = mt5.account_info()
    if a is None:
        out.append(("FAIL", "The terminal is open but not logged in to an account."))
        return out
    demo = a.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO
    out.append(("OK" if demo else "WARN", f"Account type: {'DEMO' if demo else 'REAL'}, server {a.server}."
                + ("" if demo else " This app refuses to trade on a real account unless you deliberately set MT5_AI_ALLOW_LIVE.")))
    ti = mt5.terminal_info()
    if ti is not None and not getattr(ti, "trade_allowed", True):
        out.append(("WARN", "Algo trading is OFF in the terminal (toolbar button, or Tools > Options > Expert Advisors). Reading works; placing orders will not until it is on."))
    t_now = now if now is not None else time.time()
    found = 0
    for sym in CANDIDATES:
        info = mt5.symbol_info(sym)
        if info is None:
            continue
        found += 1
        mt5.symbol_select(sym, True)
        tk = mt5.symbol_info_tick(sym)
        if tk is None or tk.bid <= 0:
            out.append(("WARN", f"{sym}: found, but no price right now (market closed or not in Market Watch)."))
        else:
            age = abs(t_now - tk.time)
            out.append(("OK" if age < 6 * 3600 else "WARN", f"{sym}: bid {tk.bid} ask {tk.ask}" + ("" if age < 6 * 3600 else " (price is old: market probably closed)")))
    if not found:
        out.append(("FAIL", "None of XAUUSDm, XAUUSD, BTCUSDm, BTCUSD exist on this account. Check the symbol names in Market Watch."))
    return out


def main() -> int:
    try:
        import MetaTrader5 as mt5
    except ImportError:
        print("FAIL  The MetaTrader5 package is not installed in this Python (it is Windows-only).")
        return 1
    try:
        results = run_checks(mt5)
    finally:
        try:
            mt5.shutdown()
        except Exception:  # noqa: BLE001
            pass
    for status, msg in results:
        print(f"{status:<5} {msg}")
    return 1 if any(s == "FAIL" for s, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
