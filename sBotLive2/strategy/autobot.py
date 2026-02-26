from __future__ import annotations
import asyncio
import time
from typing import Dict, Any, List
from collections import defaultdict

from core.logger import log
from strategy.presets import PRESETS, get_preset_names, get_preset
from strategy.auto_buy import AUTO_CFG
from strategy.exits import EXIT_CFG
from services.broker import BROKER

"""
Self-tuning strategy bot.

Every EVAL_WINDOW_SEC it:
1. Snapshots performance (PnL, win rate, avg return, drawdown) per preset
2. Scores each preset on risk-adjusted return
3. Promotes the best preset to active
4. If all presets are losing, reduces risk globally
5. Adapts parameters within the active preset based on recent trade outcomes
"""

EVAL_WINDOW_SEC = 120          # Re-evaluate every N seconds (was 45 — too fast, causes thrashing)
MIN_TRADES_TO_JUDGE = 5        # Need at least N trades before switching (was 2 — statistical noise)
COLD_START_PRESET = "conservative"    # Default on first run — maximise early returns
ADAPTATION_RATE = 0.20         # How much to nudge parameters (0-1)

AUTOBOT_STATE = {
    "enabled": False,
    "active_preset": "",
    "last_eval_ts": 0.0,
    "eval_count": 0,
    "last_switch_ts": 0.0,
    "last_switch_reason": "",
    "global_risk_mult": 1.0,    # Scales down if everything loses
    "locked_until": 0.0,        # Don't switch if recently switched
    "user_sl_pct": None,        # User-set SL%; when set, presets/adapt won't override
}

# Per-preset tracking
PRESET_STATS: Dict[str, Dict[str, Any]] = defaultdict(lambda: {
    "trades": 0,
    "wins": 0,
    "total_pnl": 0.0,
    "total_pnl_pct": 0.0,
    "peak_equity": 0.0,
    "max_dd_pct": 0.0,
    "streak_wins": 0,
    "streak_losses": 0,
    "last_trade_ts": 0.0,
    "score": 0.0,
    "active_time_sec": 0.0,
    "activated_at": 0.0,
})

# Trade log tagged by preset
PRESET_TRADES: Dict[str, List[Dict[str, Any]]] = defaultdict(list)


def _apply_preset(name: str):
    """Push a preset's params into the live AUTO_CFG and EXIT_CFG."""
    p = get_preset(name)
    if not p:
        return

    risk_mult = AUTOBOT_STATE["global_risk_mult"]

    a = p.get("auto", {})
    for k, v in a.items():
        if k == "risk_pct":
            # Don't override risk_pct if the user has set a custom value
            if AUTOBOT_STATE.get("user_risk_pct") is not None:
                continue
            AUTO_CFG[k] = max(0.02, min(0.15, v * risk_mult))  # Cap at 15% per trade (was 25%)
        elif k in AUTO_CFG:
            AUTO_CFG[k] = v

    e = p.get("exits", {})
    for k, v in e.items():
        if k in EXIT_CFG:
            # Don't override sl_pct if the user has set a custom value
            if k == "sl_pct" and AUTOBOT_STATE.get("user_sl_pct") is not None:
                continue
            EXIT_CFG[k] = v

    AUTO_CFG["enabled"] = True


def _snapshot_trades_since(ts: float) -> List[Dict[str, Any]]:
    """Get broker trades since a timestamp."""
    out = []
    for t in BROKER.trades:
        try:
            from core.utils import iso_to_ts
            trade_ts = iso_to_ts(t.get("ts", ""))
            if trade_ts >= ts:
                out.append(t)
        except Exception:
            continue
    return out


def _score_preset(name: str) -> float:
    """
    Score a preset based on its tracked performance.
    Higher = better. Uses risk-adjusted return (Sortino-like).
    """
    s = PRESET_STATS[name]
    trades = s["trades"]
    if trades < MIN_TRADES_TO_JUDGE:
        return 0.0  # Not enough data

    win_rate = s["wins"] / max(trades, 1)
    avg_pnl = s["total_pnl_pct"] / max(trades, 1)
    dd_penalty = abs(s["max_dd_pct"]) * 0.5

    # Composite: reward win rate + avg return, penalise drawdown
    score = (win_rate * 40.0) + (avg_pnl * 2.0) - dd_penalty

    # Bonus for recent activity (prefer presets we've tested recently)
    recency = time.time() - s["last_trade_ts"]
    if recency < 300:
        score += 5.0
    elif recency > 600:
        score -= 5.0

    # Streak bonus/penalty
    score += s["streak_wins"] * 2.0
    score -= s["streak_losses"] * 3.0

    s["score"] = score
    return score


def _record_trade(preset_name: str, trade: Dict[str, Any]):
    """Record a sell trade against a preset's stats."""
    s = PRESET_STATS[preset_name]
    pnl = trade.get("pnl", 0.0)
    pnl_pct = trade.get("pnl_pct", 0.0)

    s["trades"] += 1
    s["total_pnl"] += pnl
    s["total_pnl_pct"] += pnl_pct
    s["last_trade_ts"] = time.time()

    if pnl > 0:
        s["wins"] += 1
        s["streak_wins"] += 1
        s["streak_losses"] = 0
    else:
        s["streak_losses"] += 1
        s["streak_wins"] = 0

    # Track drawdown
    from services.risk import snapshot_equity
    eq = snapshot_equity()
    if eq > s["peak_equity"]:
        s["peak_equity"] = eq
    if s["peak_equity"] > 0:
        dd = (s["peak_equity"] - eq) / s["peak_equity"] * 100.0
        s["max_dd_pct"] = max(s["max_dd_pct"], dd)

    PRESET_TRADES[preset_name].append({
        "ts": time.time(),
        "pnl": pnl,
        "pnl_pct": pnl_pct,
    })

    # Trim old trades (keep last 100 per preset)
    if len(PRESET_TRADES[preset_name]) > 100:
        PRESET_TRADES[preset_name] = PRESET_TRADES[preset_name][-100:]


def _adapt_active_preset():
    """
    Micro-adapt the active preset's parameters based on
    recent trade outcomes (last 10 trades).
    """
    name = AUTOBOT_STATE["active_preset"]
    if not name:
        return

    recent = PRESET_TRADES.get(name, [])[-10:]
    if len(recent) < 2:
        return

    wins = sum(1 for t in recent if t["pnl"] > 0)
    avg_pnl = sum(t["pnl_pct"] for t in recent) / len(recent)
    win_rate = wins / len(recent)

    r = ADAPTATION_RATE

    # If losing: tighten stops, reduce risk, raise entry bar
    if win_rate < 0.35 or avg_pnl < -3.0:
        if AUTOBOT_STATE.get("user_sl_pct") is None:
            EXIT_CFG["sl_pct"] = max(2.0, EXIT_CFG["sl_pct"] * (1.0 - r * 0.5))
        if EXIT_CFG.get("sl_amount", 0.0) > 0:
            EXIT_CFG["sl_amount"] = max(0.5, EXIT_CFG["sl_amount"] * (1.0 - r * 0.5))
        EXIT_CFG["tp_pct"] = max(3.0, EXIT_CFG["tp_pct"] * (1.0 - r * 0.3))
        AUTO_CFG["risk_pct"] = max(0.03, AUTO_CFG["risk_pct"] * (1.0 - r))
        AUTO_CFG["min_buy_count"] = min(30, int(AUTO_CFG["min_buy_count"] * (1.0 + r)))
        AUTO_CFG["min_buy_ratio"] = min(0.85, AUTO_CFG["min_buy_ratio"] + 0.02)
        log.info("[autobot] adapt: tightening (win=%.0f%% avg=%.1f%%)", win_rate * 100, avg_pnl)

    # If winning well: widen trail, increase risk, let winners run
    elif win_rate > 0.60 and avg_pnl > 1.5:
        EXIT_CFG["trail_pct"] = min(15.0, EXIT_CFG["trail_pct"] * (1.0 + r * 0.3))
        EXIT_CFG["tp_pct"] = min(50.0, EXIT_CFG["tp_pct"] * (1.0 + r * 0.2))
        EXIT_CFG["tp2_pct"] = min(80.0, EXIT_CFG.get("tp2_pct", 40.0) * (1.0 + r * 0.2))
        EXIT_CFG["tp3_pct"] = min(120.0, EXIT_CFG.get("tp3_pct", 75.0) * (1.0 + r * 0.15))
        AUTO_CFG["risk_pct"] = min(AUTO_CFG["risk_pct"] * (1.0 + r * 0.5), 0.50)  # autobot can scale up to 50%, user sets base
        AUTO_CFG["cooldown_sec"] = max(3, int(AUTO_CFG["cooldown_sec"] * (1.0 - r * 0.2)))
        log.info("[autobot] adapt: loosening (win=%.0f%% avg=%.1f%%)", win_rate * 100, avg_pnl)


def _evaluate_and_switch():
    """Core evaluation: score all presets, switch if better one found."""
    now = time.time()

    # Don't switch too fast (min 60s between switches)
    if now < AUTOBOT_STATE.get("locked_until", 0.0):
        return

    # Score all presets
    scores = {}
    for name in get_preset_names():
        scores[name] = _score_preset(name)

    current = AUTOBOT_STATE["active_preset"]
    current_score = scores.get(current, 0.0)

    # Find best
    best_name = max(scores, key=scores.get)
    best_score = scores[best_name]

    # Switch if clearly better (>5 point margin) or current is negative
    should_switch = False
    reason = ""

    if not current:
        should_switch = True
        reason = "cold_start"
    elif best_name != current and best_score > current_score + 5.0:
        should_switch = True
        reason = f"better_preset({best_name}={best_score:.1f} vs {current}={current_score:.1f})"
    elif current_score < -10.0 and best_score > current_score:
        should_switch = True
        reason = f"current_losing({current}={current_score:.1f})"

    # If ALL presets are losing, reduce global risk
    all_negative = all(s < 0 for s in scores.values() if s != 0)
    if all_negative and any(s != 0 for s in scores.values()):
        AUTOBOT_STATE["global_risk_mult"] = max(0.3, AUTOBOT_STATE["global_risk_mult"] * 0.85)
        log.info("[autobot] all presets losing — risk mult → %.2f", AUTOBOT_STATE["global_risk_mult"])
    elif best_score > 15.0:
        # Recover risk faster when clearly profitable
        AUTOBOT_STATE["global_risk_mult"] = min(1.8, AUTOBOT_STATE["global_risk_mult"] * 1.15)
    elif best_score > 5.0:
        AUTOBOT_STATE["global_risk_mult"] = min(1.5, AUTOBOT_STATE["global_risk_mult"] * 1.08)

    if should_switch:
        # Track active time on old preset
        if current and PRESET_STATS[current]["activated_at"] > 0:
            PRESET_STATS[current]["active_time_sec"] += now - PRESET_STATS[current]["activated_at"]

        target = best_name if best_score > 0 else COLD_START_PRESET
        _apply_preset(target)
        AUTOBOT_STATE["active_preset"] = target
        AUTOBOT_STATE["last_switch_ts"] = now
        AUTOBOT_STATE["last_switch_reason"] = reason
        AUTOBOT_STATE["locked_until"] = now + 60.0
        PRESET_STATS[target]["activated_at"] = now
        log.info("[autobot] SWITCH → %s (reason=%s, scores=%s)",
                 target, reason, {k: f"{v:.1f}" for k, v in scores.items()})
    else:
        _adapt_active_preset()

    AUTOBOT_STATE["last_eval_ts"] = now
    AUTOBOT_STATE["eval_count"] += 1


def autobot_record_sell(trade: Dict[str, Any]):
    """Called from broker on every sell — records against active preset."""
    if not AUTOBOT_STATE["enabled"]:
        return
    name = AUTOBOT_STATE["active_preset"]
    if name:
        _record_trade(name, trade)


def autobot_get_status() -> Dict[str, Any]:
    """Return full autobot state for the API/dashboard."""
    scores = {}
    for name in get_preset_names():
        scores[name] = {
            "score": PRESET_STATS[name]["score"],
            "trades": PRESET_STATS[name]["trades"],
            "wins": PRESET_STATS[name]["wins"],
            "total_pnl": PRESET_STATS[name]["total_pnl"],
            "avg_pnl_pct": (PRESET_STATS[name]["total_pnl_pct"] / max(PRESET_STATS[name]["trades"], 1)),
            "max_dd_pct": PRESET_STATS[name]["max_dd_pct"],
            "streak_w": PRESET_STATS[name]["streak_wins"],
            "streak_l": PRESET_STATS[name]["streak_losses"],
            "active_time_sec": PRESET_STATS[name]["active_time_sec"],
        }
    from services.wallet import WALLET_STATE
    from core.state import SOL_USD
    sol_price  = float(SOL_USD.get("value") or 0)
    sol_bal    = float(WALLET_STATE.get("sol_balance") or 0)
    wallet_usd = sol_bal * sol_price
    risk_pct   = float(AUTO_CFG.get("risk_pct", 0.05))
    risk_mult  = float(AUTOBOT_STATE["global_risk_mult"])
    effective_risk_pct = risk_pct * risk_mult
    # Dollar amount that will be spent on the next trade
    risk_usd = wallet_usd * effective_risk_pct if wallet_usd > 0 else 0.0

    return {
        "enabled": AUTOBOT_STATE["enabled"],
        "active_preset": AUTOBOT_STATE["active_preset"],
        "global_risk_mult": AUTOBOT_STATE["global_risk_mult"],
        "eval_count": AUTOBOT_STATE["eval_count"],
        "last_switch_reason": AUTOBOT_STATE["last_switch_reason"],
        "stop_loss_on": EXIT_CFG["stop_loss_on"],
        "sl_pct": EXIT_CFG["sl_pct"],
        "user_sl_pct": AUTOBOT_STATE["user_sl_pct"],
        "risk_pct": round(effective_risk_pct * 100, 2),   # effective (after multiplier)
        "base_risk_pct": round(risk_pct * 100, 2),         # user's base setting
        "risk_usd": round(risk_usd, 2),                    # e.g. 3.97 ($)
        "presets": scores,
    }


async def autobot_loop():
    """Main autobot tick loop."""
    while True:
        try:
            if AUTOBOT_STATE["enabled"]:
                _evaluate_and_switch()
        except Exception as e:
            log.warning("[autobot] error: %s", e)
        await asyncio.sleep(EVAL_WINDOW_SEC)