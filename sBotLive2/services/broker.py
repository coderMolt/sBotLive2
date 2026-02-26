from __future__ import annotations
from typing import Dict, Any, List
from collections import defaultdict
from core.utils import now_iso
from core.state import SELL_LOG

class PaperBroker:
    def __init__(self, initial=10_000.0, fee=0.001):
        self.initial = initial
        self.capital = initial
        self.fee = fee
        self.pos_units: Dict[str, float] = defaultdict(float)
        self.entry: Dict[str, float] = {}
        self.trades: List[Dict[str, Any]] = []
        self._sell_hooks = []

    def register_sell_hook(self, fn):
        self._sell_hooks.append(fn)

    def buy(self, mint: str, price: float, notional: float) -> bool:
        units = (notional / max(price, 1e-12)) if notional > 0 else 0
        cost = units * price * (1 + self.fee)
        if units <= 0 or cost > self.capital:
            return False
        self.capital -= cost
        self.pos_units[mint] += units
        if mint not in self.entry:
            self.entry[mint] = price
        self.trades.append({
            "ts": now_iso(), "act": "BUY", "mint": mint,
            "units": units, "price": price, "capital": self.capital
        })
        return True

    def sell(self, mint: str, price: float, frac: float = 1.0, reason: str = "SYSTEM") -> bool:
        pos = self.pos_units.get(mint, 0.0)
        if pos <= 0:
            return False
        units = pos * max(0.0, min(frac, 1.0))
        if units <= 0:
            return False
        rev = units * price * (1 - self.fee)
        self.capital += rev
        self.pos_units[mint] -= units
        entry = self.entry.get(mint, price)
        pnl = (price - entry) * units
        pnl_pct = ((price / entry - 1.0) * 100.0) if entry > 0 else 0.0

        trade = {
            "ts": now_iso(), "act": "SELL", "mint": mint,
            "units": units, "price": price, "capital": self.capital,
            "pnl": pnl, "pnl_pct": pnl_pct, "entry": entry
        }
        self.trades.append(trade)

        SELL_LOG.append({
            "ts": now_iso(), "mint": mint, "reason": reason,
            "units": float(units), "price": float(price), "upnl_pct": float(pnl_pct)
        })

        # Notify hooks (autobot tracking)
        for hook in self._sell_hooks:
            try:
                hook(trade)
            except Exception:
                pass

        if self.pos_units[mint] <= 1e-12:
            self.entry.pop(mint, None)
        return True

BROKER = PaperBroker()