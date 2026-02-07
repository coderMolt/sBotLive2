from __future__ import annotations
import asyncio
import time
from core.state import TOKENS_RT
from core.utils import now_iso, iso_to_ts
from core.logger import log
from services.broker import BROKER

EXIT_CFG = {
    "tp_pct": 20.0,
    "sl_pct": 10.0,
    "trail_pct": 5.0,
    "inactivity_sec": 300,
    "stop_loss_on": True,
    "trailing_on": True,
}

def check_exits():
    from strategy.sniper import LIVE_MODE
    pos_snap = dict(BROKER.pos_units)
    for mint, units in pos_snap.items():
        if units <= 1e-12:
            continue
        rt = TOKENS_RT.get(mint)
        if not rt or not rt.price_usd or not rt.entry_price:
            continue

        price = rt.price_usd
        entry = rt.entry_price
        pnl_pct = (price / entry - 1.0) * 100.0

        if not rt.partial_sold and pnl_pct >= EXIT_CFG["tp_pct"]:
            _do_sell(mint, price, 0.5, "TP50", pnl_pct, rt)
            continue

        if EXIT_CFG["stop_loss_on"] and pnl_pct <= -EXIT_CFG["sl_pct"]:
            if rt.partial_sold:
                if pnl_pct <= 0:
                    _do_sell(mint, price, 1.0, "BE_STOP", pnl_pct, rt)
            else:
                _do_sell(mint, price, 1.0, "STOP", pnl_pct, rt)
            continue

        if EXIT_CFG["trailing_on"] and rt.partial_sold:
            rt.trailing_high = max(rt.trailing_high or price, price)
            drop = (rt.trailing_high - price) / rt.trailing_high * 100.0 if rt.trailing_high > 0 else 0.0
            if drop >= EXIT_CFG["trail_pct"]:
                _do_sell(mint, price, 1.0, "TRAIL", pnl_pct, rt)
                continue

        if EXIT_CFG["inactivity_sec"] > 0:
            last_ts = iso_to_ts(rt.updated_at) if rt.updated_at else 0.0
            if last_ts > 0 and (time.time() - last_ts) >= EXIT_CFG["inactivity_sec"]:
                _do_sell(mint, price, 1.0, "IDLE", pnl_pct, rt)
                continue


def _do_sell(mint, price, frac, reason, pnl_pct, rt):
    from strategy.sniper import LIVE_MODE
    from services.wallet import WALLET_STATE

    is_partial = (frac < 1.0)

    # Always record in paper broker for tracking
    BROKER.sell(mint, price, frac, reason=reason)

    # If live mode + wallet connected, also execute real sell
    if LIVE_MODE.get("enabled") and WALLET_STATE.get("connected") and WALLET_STATE.get("mode") == "full":
        try:
            from services.live_exec import live_sell_jupiter
            loop = asyncio.get_event_loop()
            asyncio.ensure_future(live_sell_jupiter(mint, frac), loop=loop)
            log.info("[exit] LIVE %s %s @ $%.10f (%.1f%%)", reason, mint[:6], price, pnl_pct)
        except Exception as e:
            log.warning("[exit] live sell failed: %s", e)
    else:
        log.info("[exit] PAPER %s %s @ $%.10f (%.1f%%)", reason, mint[:6], price, pnl_pct)

    # Update runtime state
    if is_partial:
        rt.partial_sold = True
        rt.position_units = BROKER.pos_units.get(mint, 0.0)
        rt.trailing_high = max(rt.trailing_high or price, price)
    else:
        rt.in_position = False
        rt.partial_sold = False
        rt.entry_price = None
        rt.position_units = 0.0
        rt.trailing_high = 0.0
        rt.pos_open_ts = None