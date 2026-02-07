from __future__ import annotations
import time
from typing import Tuple
from core.config import SESSION_PT_PCT, SESSION_SL_PCT
from services.analytics import broker_snapshot
from core.state import SESSION_STATE
from services.broker import BROKER

def session_kill_switch() -> Tuple[bool, str]:
    snap = broker_snapshot()
    equity = snap.get("equity", 0.0)
    if equity <= 0:
        return False, ""

    if equity > SESSION_STATE["peak"]:
        SESSION_STATE["peak"] = equity

    peak = SESSION_STATE["peak"]
    if peak <= 0:
        return False, ""

    dd = (peak - equity) / peak * 100.0

    if SESSION_SL_PCT > 0 and dd >= SESSION_SL_PCT:
        SESSION_STATE["paused_until"] = time.time() + 20 * 60
        return True, f"drawdown_{dd:.2f}%"

    initial = BROKER.initial
    gain = ((equity - initial) / initial * 100.0) if initial > 0 else 0.0
    if SESSION_PT_PCT > 0 and gain >= SESSION_PT_PCT:
        SESSION_STATE["paused_until"] = time.time() + 20 * 60
        return True, f"profit_target_{gain:.2f}%"

    if time.time() < SESSION_STATE.get("paused_until", 0.0):
        return True, "paused"

    return False, ""