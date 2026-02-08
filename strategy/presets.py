from __future__ import annotations
from typing import Dict, Any, List

"""
Strategy presets — each defines a set of entry/exit parameters.
The auto-bot rotates between these and shifts weight toward
whichever produces the best risk-adjusted returns.
"""

PRESETS: Dict[str, Dict[str, Any]] = {
    "momentum": {
        "label": "Momentum",
        "desc": "High buy-ratio, rising price, quick TP",
        "auto": {
            "min_buy_ratio": 0.60,
            "min_buy_count": 6,
            "min_price_rise_pct": 3.0,
            "max_score": 80,
            "min_liq": 0,
            "only_creates": False,
            "risk_pct": 0.10,
            "max_open": 3,
            "cooldown_sec": 10,
            "use_indicators": True,
        },
        "exits": {
            "tp_pct": 18.0,
            "tp2_pct": 35.0,
            "sl_pct": 7.0,
            "sl_amount": 0.0,
            "trail_pct": 4.0,
            "inactivity_sec": 180,
            "stop_loss_on": True,
            "trailing_on": True,
            "breakeven_after_tp": True,
        },
    },
    "sniper": {
        "label": "Sniper",
        "desc": "Fresh creates only, fast in/out, tight stops",
        "auto": {
            "min_buy_ratio": 0.55,
            "min_buy_count": 3,
            "min_price_rise_pct": 0.0,
            "max_score": 100,
            "min_liq": 0,
            "only_creates": True,
            "risk_pct": 0.08,
            "max_open": 4,
            "cooldown_sec": 6,
            "use_indicators": False,
        },
        "exits": {
            "tp_pct": 25.0,
            "tp2_pct": 50.0,
            "sl_pct": 10.0,
            "sl_amount": 0.0,
            "trail_pct": 5.0,
            "inactivity_sec": 120,
            "stop_loss_on": True,
            "trailing_on": True,
            "breakeven_after_tp": True,
        },
    },
    "conservative": {
        "label": "Conservative",
        "desc": "High score filter, high liq, wide trail",
        "auto": {
            "min_buy_ratio": 0.60,
            "min_buy_count": 15,
            "min_price_rise_pct": 3.0,
            "max_score": 50,
            "min_liq": 500,
            "only_creates": False,
            "risk_pct": 0.06,
            "max_open": 2,
            "cooldown_sec": 30,
            "use_indicators": True,
        },
        "exits": {
            "tp_pct": 12.0,
            "tp2_pct": 25.0,
            "sl_pct": 5.0,
            "sl_amount": 0.0,
            "trail_pct": 3.0,
            "inactivity_sec": 300,
            "stop_loss_on": True,
            "trailing_on": True,
            "breakeven_after_tp": True,
        },
    },
    "scalper": {
        "label": "Scalper",
        "desc": "Rapid small bets, very tight TP/SL",
        "auto": {
            "min_buy_ratio": 0.55,
            "min_buy_count": 5,
            "min_price_rise_pct": 1.0,
            "max_score": 100,
            "min_liq": 0,
            "only_creates": False,
            "risk_pct": 0.05,
            "max_open": 5,
            "cooldown_sec": 5,
            "use_indicators": False,
        },
        "exits": {
            "tp_pct": 8.0,
            "tp2_pct": 18.0,
            "sl_pct": 4.0,
            "sl_amount": 0.0,
            "trail_pct": 2.0,
            "inactivity_sec": 90,
            "stop_loss_on": True,
            "trailing_on": True,
            "breakeven_after_tp": True,
        },
    },
    "whale_follow": {
        "label": "Whale Follow",
        "desc": "High txn count, strong ratio, ride the wave",
        "auto": {
            "min_buy_ratio": 0.70,
            "min_buy_count": 20,
            "min_price_rise_pct": 8.0,
            "max_score": 70,
            "min_liq": 1000,
            "only_creates": False,
            "risk_pct": 0.12,
            "max_open": 2,
            "cooldown_sec": 20,
            "use_indicators": True,
        },
        "exits": {
            "tp_pct": 30.0,
            "tp2_pct": 60.0,
            "sl_pct": 10.0,
            "sl_amount": 0.0,
            "trail_pct": 7.0,
            "inactivity_sec": 240,
            "stop_loss_on": True,
            "trailing_on": True,
            "breakeven_after_tp": True,
        },
    },
    "aggressive": {
        "label": "Aggressive",
        "desc": "High risk/reward, strong signals only, let winners run",
        "auto": {
            "min_buy_ratio": 0.65,
            "min_buy_count": 4,
            "min_price_rise_pct": 2.0,
            "max_score": 90,
            "min_liq": 0,
            "only_creates": False,
            "risk_pct": 0.15,
            "max_open": 4,
            "cooldown_sec": 8,
            "use_indicators": True,
        },
        "exits": {
            "tp_pct": 20.0,
            "tp2_pct": 45.0,
            "sl_pct": 8.0,
            "sl_amount": 0.0,
            "trail_pct": 5.0,
            "inactivity_sec": 150,
            "stop_loss_on": True,
            "trailing_on": True,
            "breakeven_after_tp": True,
        },
    },
}

def get_preset_names() -> List[str]:
    return list(PRESETS.keys())

def get_preset(name: str) -> Dict[str, Any]:
    return PRESETS.get(name, {})