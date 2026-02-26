from __future__ import annotations
import asyncio
import time
from core.state import TOKENS_RT
from core.utils import now_iso, iso_to_ts
from core.logger import log
from services.broker import BROKER

EXIT_CFG = {
    "tp_pct": 15.0,
    "tp2_pct": 30.0,
    "tp3_pct": 60.0,
    "sl_pct": 7.0,
    "sl_amount": 0.0,
    "trail_pct": 4.0,
    "inactivity_sec": 180,
    "stop_loss_on": True,
    "trailing_on": True,
    "breakeven_after_tp": True,
    "breakeven_buffer_pct": 1.5,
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

        # ── Tier 1 TP: sell 33% at tp_pct — keep more position to ride further gains ──
        if not rt.partial_sold and pnl_pct >= EXIT_CFG["tp_pct"]:
            _do_sell(mint, price, 0.33, "TP33", pnl_pct, rt)
            continue

        # ── Tier 3 TP: sell remaining at tp3_pct ──
        # Note: TP3 is checked before TP2 intentionally — TP3 has a higher threshold
        # and if price jumps past TP2 directly to TP3 level, we want full exit,
        # not a half-exit. This prevents TP2's continue from shadowing TP3.
        tp3 = EXIT_CFG.get("tp3_pct", 0.0)
        if rt.partial_sold and tp3 > 0 and pnl_pct >= tp3:
            remaining = BROKER.pos_units.get(mint, 0.0)
            if remaining > 1e-12:
                _do_sell(mint, price, 1.0, "TP3", pnl_pct, rt)
                continue

        # ── Tier 2 TP: sell 50% of remaining at tp2_pct ──
        tp2 = EXIT_CFG.get("tp2_pct", 0.0)
        if rt.partial_sold and tp2 > 0 and pnl_pct >= tp2:
            remaining = BROKER.pos_units.get(mint, 0.0)
            if remaining > 1e-12:
                _do_sell(mint, price, 0.5, "TP2", pnl_pct, rt)
                continue

        # ── Pre-TP trailing: protect unrealized gains before TP1 ──
        # Only activate above 10% profit (or 80% of TP target) to avoid killing
        # normal meme-coin volatility before the position has had a real run.
        if not rt.partial_sold and EXIT_CFG["trailing_on"]:
            rt.trailing_high = max(rt.trailing_high or price, price)
            pretrail_floor = max(10.0, EXIT_CFG["tp_pct"] * 0.80)
            if pnl_pct > pretrail_floor:
                drop = (rt.trailing_high - price) / rt.trailing_high * 100.0 if rt.trailing_high > 0 else 0.0
                effective_trail = EXIT_CFG["trail_pct"] * 2.0
                if drop >= effective_trail:
                    _do_sell(mint, price, 1.0, "PRETRAIL", pnl_pct, rt)
                    continue

        # ── Stop loss ──
        if EXIT_CFG["stop_loss_on"]:
            # After partial TP: use breakeven stop (entry price) if enabled
            if rt.partial_sold and EXIT_CFG.get("breakeven_after_tp", True):
                if pnl_pct <= -EXIT_CFG["breakeven_buffer_pct"]:
                    _do_sell(mint, price, 1.0, "BE_STOP", pnl_pct, rt)
                    continue
            elif pnl_pct <= -EXIT_CFG["sl_pct"]:
                _do_sell(mint, price, 1.0, "STOP", pnl_pct, rt)
                continue

            # Fixed-amount stop loss
            sl_amt = EXIT_CFG.get("sl_amount", 0.0)
            if sl_amt > 0:
                pnl_dollar = (price - entry) * units
                if pnl_dollar <= -sl_amt:
                    _do_sell(mint, price, 1.0, "STOP_AMT", pnl_pct, rt)
                    continue

        # ── Adaptive trailing stop ──
        if EXIT_CFG["trailing_on"] and rt.partial_sold:
            rt.trailing_high = max(rt.trailing_high or price, price)
            drop = (rt.trailing_high - price) / rt.trailing_high * 100.0 if rt.trailing_high > 0 else 0.0

            # Adaptive trail: widen when deeply in profit, tighten near entry
            base_trail = EXIT_CFG["trail_pct"]
            if pnl_pct > 50.0:
                effective_trail = base_trail * 1.5  # Let winners run
            elif pnl_pct > 20.0:
                effective_trail = base_trail * 1.2
            else:
                effective_trail = base_trail

            if drop >= effective_trail:
                _do_sell(mint, price, 1.0, "TRAIL", pnl_pct, rt)
                continue

        # ── Inactivity exit ──
        # Use position-open timestamp so a live price feed doesn't prevent the timer
        # from firing on dead/flat tokens. Guard: don't exit if already in profit.
        if EXIT_CFG["inactivity_sec"] > 0 and rt.pos_open_ts:
            open_ts = iso_to_ts(rt.pos_open_ts)
            if open_ts > 0 and (time.time() - open_ts) >= EXIT_CFG["inactivity_sec"] and pnl_pct < 5.0:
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