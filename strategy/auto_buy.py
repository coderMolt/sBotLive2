from __future__ import annotations
import asyncio
import time
from typing import List
from core.state import TOKENS_META, TOKENS_RT
from core.utils import now_iso
from core.logger import log
from services.broker import BROKER
from services.risk import risk_gate

AUTO_CFG = {
    "enabled": False,
    "max_open": 3,
    "cooldown_sec": 15,
    "risk_pct": 0.10,
    "min_buy_ratio": 0.55,
    "min_buy_count": 5,
    "min_price_rise_pct": 0.0,
    "max_score": 100.0,
    "min_liq": 0.0,
    "only_creates": False,
}

_LAST_BUY_TS: float = 0.0
_BOUGHT_SET: set = set()


def auto_buy_scan():
    global _LAST_BUY_TS

    if not AUTO_CFG["enabled"]:
        return

    now = time.time()
    if (now - _LAST_BUY_TS) < AUTO_CFG["cooldown_sec"]:
        return

    open_count = sum(1 for u in dict(BROKER.pos_units).values() if u > 1e-12)
    if open_count >= AUTO_CFG["max_open"]:
        return

    candidates = _rank_candidates()
    bought = 0

    for mint, score in candidates:
        if open_count + bought >= AUTO_CFG["max_open"]:
            break

        rt = TOKENS_RT.get(mint)
        if not rt or not rt.price_usd or rt.price_usd <= 0:
            continue

        notional = BROKER.capital * AUTO_CFG["risk_pct"]
        ok_gate, reason = risk_gate(notional)
        if not ok_gate:
            continue

        price = rt.price_usd

        from strategy.sniper import LIVE_MODE
        from services.wallet import WALLET_STATE

        if LIVE_MODE.get("enabled") and WALLET_STATE.get("connected") and WALLET_STATE.get("mode") == "full":
            # Live buy
            try:
                from services.live_exec import live_buy_jupiter
                loop = asyncio.get_event_loop()

                async def _do_live_buy(m=mint, n=notional, p=price, r=rt):
                    ok, entry, sig = await live_buy_jupiter(m, n)
                    if ok:
                        entry = entry or p
                        r.in_position = True
                        r.entry_price = entry
                        r.position_units = n / max(entry, 1e-12)
                        r.pos_open_ts = now_iso()
                        r.trailing_high = entry
                        r.partial_sold = False
                        BROKER.buy(m, entry, n)
                        _BOUGHT_SET.add(m)
                        log.info("[auto_buy] LIVE BUY %s @ $%.10f sig=%s", m[:6], entry, (sig or '')[:12])

                asyncio.ensure_future(_do_live_buy(), loop=loop)
                bought += 1
            except Exception as e:
                log.warning("[auto_buy] live buy error: %s", e)
        else:
            # Paper buy
            if BROKER.buy(mint, price, notional):
                rt.in_position = True
                rt.entry_price = price
                rt.position_units = BROKER.pos_units.get(mint, 0.0)
                rt.pos_open_ts = now_iso()
                rt.trailing_high = price
                rt.partial_sold = False
                _BOUGHT_SET.add(mint)
                bought += 1
                log.info("[auto_buy] PAPER BUY %s @ $%.10f (score=%.2f)", mint[:6], price, score)

    if bought > 0:
        _LAST_BUY_TS = time.time()


def _rank_candidates() -> List[tuple]:
    scored = []
    meta_snap = dict(TOKENS_META)
    for mint, meta in meta_snap.items():
        rt = TOKENS_RT.get(mint)
        if not rt or not rt.price_usd:
            continue
        if rt.in_position or mint in _BOUGHT_SET:
            continue
        if AUTO_CFG["only_creates"] and not meta.is_create:
            continue
        if AUTO_CFG["max_score"] < 100 and meta.score_norm > AUTO_CFG["max_score"]:
            continue
        if AUTO_CFG["min_liq"] > 0 and meta.total_liquidity < AUTO_CFG["min_liq"]:
            continue
        total_txns = (rt.buy_count or 0) + (rt.sell_count or 0)
        if total_txns < AUTO_CFG["min_buy_count"]:
            continue
        ratio = rt.buy_ratio or 0.0
        if ratio < AUTO_CFG["min_buy_ratio"]:
            continue
        if AUTO_CFG["min_price_rise_pct"] > 0:
            if rt.initial_price and rt.price_usd:
                rise = (rt.price_usd - rt.initial_price) / rt.initial_price * 100.0
                if rise < AUTO_CFG["min_price_rise_pct"]:
                    continue
            else:
                continue
        score = 0.0
        score += min(ratio, 1.0) * 40.0
        score += min(total_txns / 50.0, 1.0) * 20.0
        if rt.initial_price and rt.price_usd and rt.initial_price > 0:
            rise_pct = (rt.price_usd - rt.initial_price) / rt.initial_price * 100.0
            score += min(max(rise_pct, 0) / 50.0, 1.0) * 20.0
        if meta.score_norm > 0:
            score += max(0, (100.0 - meta.score_norm) / 100.0) * 20.0
        scored.append((mint, score))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:10]