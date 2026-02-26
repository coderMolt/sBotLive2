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
    from strategy.sniper import LIVE_MODE
    from services.wallet import WALLET_STATE
    from core.state import SOL_USD, LIVE_STATE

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

    # ── Live mode: replace paper equity/capital with real wallet values ──────
    # Use real wallet values whenever a wallet is connected — not just when
    # LIVE_MODE is on. This way Equity/Cap/SOL reflect reality immediately
    # after connecting, regardless of whether paper or live trading is active.
    is_live = LIVE_MODE.get("enabled", False)
    sol_price = float(SOL_USD.get("value") or 0)
    sol_bal   = float(WALLET_STATE.get("sol_balance") or 0)
    wallet_usd = sol_bal * sol_price
    wallet_connected = bool(WALLET_STATE.get("connected") and sol_price > 0)

    if wallet_connected:
        # Real equity = available SOL in USD + open position value
        live_equity   = wallet_usd + snap["open_value"]
        live_capital  = wallet_usd   # SOL available to deploy

        # Return% vs the equity captured at the moment live mode was switched on
        live_initial  = LIVE_STATE.get("initial_equity") or live_equity
        live_return   = ((live_equity - live_initial) / live_initial * 100.0) if live_initial > 0 else 0.0

        # Max DD: rebuild curve using live equity as the starting point
        live_curve = [live_initial]
        for t in sells:
            units = t.get("units", 0.0)
            price = t.get("price", 0.0)
            entry = t.get("entry", 0.0)
            fee   = BROKER.fee
            rev   = units * price * (1 - fee)
            cost  = units * entry * (1 + fee)
            live_curve.append(live_curve[-1] + rev - cost)
        live_curve.append(live_equity)

        live_peak = -1e18
        live_max_dd = 0.0
        for c in live_curve:
            live_peak = max(live_peak, c)
            dd = (c - live_peak) / (live_peak or 1.0)
            live_max_dd = min(live_max_dd, dd)

        return {
            "capital":            float(live_capital),
            "equity":             float(live_equity),
            "open_value":         float(snap["open_value"]),
            "return_percent":     float(live_return),
            "max_dd_percent":     float(live_max_dd * 100.0),
            "trades":             len(trades),
            "win_rate_percent":   (wins / len(sells) * 100.0) if sells else 0.0,
            "total_pnl":          float(total_pnl),
            "avg_pnl_percent":    float(avg_pnl_pct),
            "best_trade_percent": float(best),
            "worst_trade_percent":float(worst),
            "wallet_usd":         float(wallet_usd),
            "sol_balance":        float(sol_bal),
            "is_live":            is_live,
        }

    # ── Paper mode: original logic ────────────────────────────────────────────
    return {
        "capital":            float(BROKER.capital),
        "equity":             float(snap["equity"]),
        "open_value":         float(snap["open_value"]),
        "return_percent":     float((snap["equity"] - BROKER.initial) / BROKER.initial * 100.0),
        "max_dd_percent":     float(max_dd * 100.0),
        "trades":             len(trades),
        "win_rate_percent":   (wins / len(sells) * 100.0) if sells else 0.0,
        "total_pnl":          float(total_pnl),
        "avg_pnl_percent":    float(avg_pnl_pct),
        "best_trade_percent": float(best),
        "worst_trade_percent":float(worst),
        "wallet_usd":         float(wallet_usd),
        "sol_balance":        float(sol_bal),
        "is_live":            False,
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