from __future__ import annotations
import asyncio
from core.config import (
    OC_ONLY_CREATES, OC_BUY_IMMEDIATE, OC_ENFORCE_TXN, OC_MIN_TXN,
    ENFORCE_RISE, MIN_RISE_PCT, ENFORCE_TARGET_PRICE, TARGET_ENTRY_PRICE, RISK_PCT,
    PRE_BUY_MAX_SCORE, PRE_BUY_MIN_LIQ,
)
from core.state import TOKENS_META, TOKENS_RT
from core.utils import now_iso
from core.logger import log
from services.broker import BROKER
from services.risk import risk_gate
from services.live_exec import live_buy_jupiter
from services.safety import pre_buy_check
from strategy.session import session_kill_switch

LIVE_MODE = {"enabled": False}


def _rise_ok(mint):
    if not ENFORCE_RISE or MIN_RISE_PCT <= 0:
        return True
    rt = TOKENS_RT.get(mint)
    if not rt or not rt.initial_price or not rt.price_usd:
        return False
    return (rt.price_usd - rt.initial_price) / rt.initial_price * 100.0 >= MIN_RISE_PCT


def _target_ok(mint):
    if not ENFORCE_TARGET_PRICE or TARGET_ENTRY_PRICE <= 0:
        return True
    rt = TOKENS_RT.get(mint)
    if not rt or rt.price_usd is None:
        return False
    return rt.price_usd <= TARGET_ENTRY_PRICE


async def _pre_buy_safety(mint):
    """Investigate token safety before buying; returns True if safe."""
    try:
        safe, reason = await pre_buy_check(
            mint, max_score=PRE_BUY_MAX_SCORE, min_liq=PRE_BUY_MIN_LIQ,
        )
        if not safe:
            log.info("[sniper] SKIP %s — pre-buy safety: %s", mint[:8], reason)
        return safe
    except Exception as e:
        log.warning("[safety] %s error: %s", mint[:6], e)
        return False  # fail-closed: block buy when safety check errors


def process_mint(mint, created=False):
    meta = TOKENS_META.get(mint)
    if not meta:
        return
    if OC_ONLY_CREATES and not (created or meta.is_create):
        return
    paused, reason = session_kill_switch()
    if paused:
        return
    if OC_BUY_IMMEDIATE:
        rt = TOKENS_RT.get(mint)
        if not rt:
            return
        if OC_ENFORCE_TXN:
            if (rt.buy_count or 0) + (rt.sell_count or 0) < OC_MIN_TXN:
                return
        if not _rise_ok(mint) or not _target_ok(mint):
            return
        price = rt.price_usd or 0.0
        if price <= 0:
            return
        # Use real wallet balance when live, paper capital otherwise
        if LIVE_MODE["enabled"]:
            from services.wallet import WALLET_STATE
            from core.state import SOL_USD
            sol_price = float(SOL_USD.get("value") or 0)
            sol_bal   = float(WALLET_STATE.get("sol_balance") or 0)
            capital_base = sol_bal * sol_price
        else:
            capital_base = BROKER.capital
        if capital_base <= 0:
            return
        notional = capital_base * RISK_PCT
        ok_gate, _ = risk_gate(notional)
        if not ok_gate:
            return

        if LIVE_MODE["enabled"]:
            async def _live():
                from services.wallet import WALLET_STATE
                if not WALLET_STATE["connected"]:
                    return
                safe = await _pre_buy_safety(mint)
                if not safe:
                    return
                ok, entry, _src = await live_buy_jupiter(mint, notional)
                if ok:
                    rt.in_position = True
                    rt.entry_price = entry
                    rt.position_units = notional / max(entry or 1e-9, 1e-9)
                    rt.pos_open_ts = now_iso()
                    rt.trailing_high = entry
                    rt.partial_sold = False
                    log.info("[sniper] LIVE BUY %s @ $%.10f", mint[:6], entry)
            asyncio.create_task(_live())
        else:
            async def _paper():
                safe = await _pre_buy_safety(mint)
                if not safe:
                    return
                if BROKER.buy(mint, price, notional):
                    rt.in_position = True
                    rt.entry_price = price
                    rt.position_units = BROKER.pos_units.get(mint, 0.0)
                    rt.pos_open_ts = now_iso()
                    rt.trailing_high = price
                    rt.partial_sold = False
                    log.info("[sniper] PAPER BUY %s @ $%.10f", mint[:6], price)
            asyncio.create_task(_paper())