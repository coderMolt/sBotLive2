from __future__ import annotations
from typing import Tuple
from core.config import MAX_OPEN_POS, MAX_GROSS_EXPOSURE_PCT
from services.broker import BROKER
from core.state import TOKENS_RT

def snapshot_equity() -> float:
    open_val = 0.0
    pos_snap = dict(BROKER.pos_units)
    for mint, units in pos_snap.items():
        if units <= 1e-12:
            continue
        rt = TOKENS_RT.get(mint)
        price = rt.price_usd if rt else 0.0
        open_val += units * (price or 0.0)
    return float(BROKER.capital + open_val)

def risk_gate(notional: float) -> Tuple[bool, str]:
    pos_snap = dict(BROKER.pos_units)
    open_pos = sum(1 for u in pos_snap.values() if u > 1e-12)
    if open_pos >= MAX_OPEN_POS:
        return False, "max_positions"
    equity = snapshot_equity()
    open_val = equity - BROKER.capital
    if (open_val + notional) > equity * MAX_GROSS_EXPOSURE_PCT:
        return False, "exposure_cap"
    return True, ""