from __future__ import annotations
from typing import Dict, Any
from core.state import TOKENS_RT, PRICE_HISTORY
from services.broker import BROKER
from core.ta import rsi, macd_hist, bollinger, rate_of_change

def broker_snapshot() -> Dict[str, float]:
    open_val = 0.0
    pos_snap = dict(BROKER.pos_units)
    for mint, units in pos_snap.items():
        if units <= 1e-12:
            continue
        rt = TOKENS_RT.get(mint)
        price = rt.price_usd if rt else 0.0
        open_val += units * (price or 0.0)
    return {
        "open_value": float(open_val),
        "equity": float(BROKER.capital + open_val),
        "cash": float(BROKER.capital),
    }

def token_indicators(mint: str) -> Dict[str, Any]:
    prices = list(PRICE_HISTORY.get(mint, []))
    r = rsi(prices) if prices else None
    m = macd_hist(prices) if prices else None
    lo, mid, hi = bollinger(prices) if prices else (None, None, None)
    roc = rate_of_change(prices) if prices else None
    return {"rsi": r, "macd_hist": m, "bb_lo": lo, "bb_mid": mid, "bb_hi": hi, "roc": roc}

def broker_perf() -> Dict[str, Any]:
    trades = list(BROKER.trades)
    sells = [t for t in trades if t["act"] == "SELL"]
    wins = sum(1 for t in sells if t.get("pnl", 0) > 0)
    total_pnl = sum(t.get("pnl", 0) for t in sells)
    avg_pnl_pct = (sum(t.get("pnl_pct", 0) for t in sells) / len(sells)) if sells else 0.0
    best = max((t.get("pnl_pct", 0) for t in sells), default=0.0)
    worst = min((t.get("pnl_pct", 0) for t in sells), default=0.0)

    realized_equity = BROKER.initial
    curve = [realized_equity]
    for t in sells:
        units = t.get("units", 0.0)
        price = t.get("price", 0.0)
        entry = t.get("entry", 0.0)
        fee = BROKER.fee
        rev = units * price * (1 - fee)
        cost = units * entry * (1 + fee)
        net_pnl = rev - cost
        realized_equity += net_pnl
        curve.append(realized_equity)

    peak = -1e18
    max_dd = 0.0
    for c in curve:
        peak = max(peak, c)
        dd = (c - peak) / (peak or 1.0)
        max_dd = min(max_dd, dd)

    snap = broker_snapshot()
    return {
        "capital": float(BROKER.capital),
        "return_percent": float((snap["equity"] - BROKER.initial) / BROKER.initial * 100.0),
        "max_dd_percent": float(max_dd * 100.0),
        "trades": len(trades),
        "win_rate_percent": (wins / len(sells) * 100.0) if sells else 0.0,
        "total_pnl": float(total_pnl),
        "avg_pnl_percent": float(avg_pnl_pct),
        "best_trade_percent": float(best),
        "worst_trade_percent": float(worst),
        **snap,
    }

def broker_summary() -> Dict[str, Any]:
    trades = list(BROKER.trades)
    sells = [t for t in trades if t["act"] == "SELL"]
    buys  = [t for t in trades if t["act"] == "BUY"]

    mint_stats: Dict[str, Dict[str, Any]] = {}
    for t in trades:
        m = t["mint"]
        if m not in mint_stats:
            mint_stats[m] = {"buys": 0, "sells": 0, "pnl": 0.0}
        if t["act"] == "BUY":
            mint_stats[m]["buys"] += 1
        elif t["act"] == "SELL":
            mint_stats[m]["sells"] += 1
            mint_stats[m]["pnl"] += t.get("pnl", 0.0)

    ranked = sorted(mint_stats.items(), key=lambda kv: kv[1]["pnl"], reverse=True)
    top_winners = [{"mint": m, **s} for m, s in ranked[:5] if s["pnl"] > 0]
    top_losers  = [{"mint": m, **s} for m, s in ranked[-5:] if s["pnl"] < 0]

    perf = broker_perf()
    return {
        "ok": True,
        "total_buys": len(buys),
        "total_sells": len(sells),
        "total_pnl": perf.get("total_pnl", 0.0),
        "return_pct": perf.get("return_percent", 0.0),
        "win_rate_pct": perf.get("win_rate_percent", 0.0),
        "avg_pnl_pct": perf.get("avg_pnl_percent", 0.0),
        "best_trade_pct": perf.get("best_trade_percent", 0.0),
        "worst_trade_pct": perf.get("worst_trade_percent", 0.0),
        "max_dd_pct": perf.get("max_dd_percent", 0.0),
        "unique_mints_traded": len(mint_stats),
        "top_winners": top_winners,
        "top_losers": top_losers,
    }