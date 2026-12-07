"""Terminal adapters. READ-ONLY: no function here sends, modifies or closes an order."""
from decimal import Decimal
from typing import Optional, Protocol


class Terminal(Protocol):
    def initialize(self) -> None: ...
    def account(self) -> dict: ...
    def positions(self) -> list[dict]: ...
    def tick(self, broker_symbol: str) -> Optional[tuple[str, str]]: ...  # (bid, ask) as exact strings
    def shutdown(self) -> None: ...


class MT5Terminal:
    """Attaches to the MetaTrader 5 desktop terminal that is already logged in (Windows only)."""

    def __init__(self, path: Optional[str] = None):
        import MetaTrader5 as mt5
        self.mt5, self.path, self._digits = mt5, path, {}

    def initialize(self) -> None:
        ok = self.mt5.initialize(self.path) if self.path else self.mt5.initialize()
        if not ok:
            raise RuntimeError(f"Could not attach to MetaTrader 5: {self.mt5.last_error()}. "
                               "Open the terminal and log in to your DEMO account first.")

    def account(self) -> dict:
        a = self.mt5.account_info()
        if a is None:
            raise RuntimeError("Terminal is not logged in to an account.")
        mode = {self.mt5.ACCOUNT_TRADE_MODE_DEMO: "DEMO", self.mt5.ACCOUNT_TRADE_MODE_CONTEST: "CONTEST",
                self.mt5.ACCOUNT_TRADE_MODE_REAL: "REAL"}.get(a.trade_mode, "UNKNOWN")
        return {"login": str(a.login), "server": a.server, "trade_mode": mode, "currency": a.currency,
                "leverage": int(a.leverage), "balance": str(Decimal(str(a.balance))),
                "equity": str(Decimal(str(a.equity))), "margin": str(Decimal(str(a.margin))),
                "free_margin": str(Decimal(str(a.margin_free))), "profit": str(Decimal(str(a.profit)))}

    def positions(self) -> list[dict]:
        out = []
        for p in self.mt5.positions_get() or []:
            out.append({"ticket": str(p.ticket), "symbol": p.symbol,
                        "side": "buy" if p.type == self.mt5.POSITION_TYPE_BUY else "sell",
                        "volume": str(Decimal(str(p.volume))), "price_open": str(Decimal(str(p.price_open))),
                        "profit": str(Decimal(str(p.profit)))})
        return out

    def tick(self, broker_symbol: str) -> Optional[tuple[str, str]]:
        if broker_symbol not in self._digits:
            self.mt5.symbol_select(broker_symbol, True)  # add to Market Watch (a view setting, not a trade)
            info = self.mt5.symbol_info(broker_symbol)
            if info is None:
                return None
            self._digits[broker_symbol] = info.digits
        t = self.mt5.symbol_info_tick(broker_symbol)
        if t is None or t.bid <= 0 or t.ask <= 0:
            return None
        d = self._digits[broker_symbol]
        return f"{t.bid:.{d}f}", f"{t.ask:.{d}f}"

    def shutdown(self) -> None:
        self.mt5.shutdown()
