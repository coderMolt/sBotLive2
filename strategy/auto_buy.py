from __future__ import annotations
import asyncio
import time
from typing import List
from core.state import TOKENS_META, TOKENS_RT, PRICE_HISTORY, TRADE_DEQUE
from core.utils import now_iso
from core.logger import log
from core.ta import rsi, macd_hist, rate_of_change, obv_trend
from services.broker import BROKER
from services.risk import risk_gate

AUTO_CFG = {
    "enabled": False,
    "max_open": 3,
    "cooldown_sec": 15,
    "risk_pct": 0.05,
    "min_buy_ratio": 0.65,
    "min_buy_count": 15,
    "min_price_rise_pct": 2.0,
    "max_score": 50.0,
    "min_liq": 5000.0,
    "only_creates": False,
    "use_indicators": True,
    "re_entry_cooldown": 60.0,
    "pre_buy_safety": True,
    "max_creator_pct": 10.0,
    "max_top10_pct": 40.0,
    "reject_freeze_auth": True,
    "reject_mint_auth": True,
}

_LAST_BUY_TS: float = 0.0
_BOUGHT_TIMES: dict = {}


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

        # Dynamic position sizing: scale risk by signal strength
        base_risk = AUTO_CFG["risk_pct"]
        risk_mult = 0.7 + (min(score, 100.0) / 100.0) * 0.3  # Max multiplier is 1.0
        notional = BROKER.capital * min(base_risk * risk_mult, 0.50) # Cap at 50% max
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
                        _BOUGHT_TIMES[m] = time.time()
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
                _BOUGHT_TIMES[mint] = time.time()
                bought += 1
                log.info("[auto_buy] PAPER BUY %s @ $%.10f (score=%.2f)", mint[:6], price, score)

    if bought > 0:
        _LAST_BUY_TS = time.time()


def _rank_candidates() -> List[tuple]:
    scored = []
    meta_snap = dict(TOKENS_META)
    use_ta = AUTO_CFG.get("use_indicators", True)
    require_safety = AUTO_CFG.get("pre_buy_safety", True)
    for mint, meta in meta_snap.items():
        rt = TOKENS_RT.get(mint)
        if not rt or not rt.price_usd:
            continue
        if rt.in_position:
            continue
        last_buy = _BOUGHT_TIMES.get(mint, 0.0)
        if last_buy > 0 and (time.time() - last_buy) < AUTO_CFG["re_entry_cooldown"]:
            continue
        if AUTO_CFG["only_creates"] and not meta.is_create:
            continue
        # Pre-buy safety: skip tokens not yet investigated by enrichment
        if require_safety and meta.name == "Unknown":
            continue
        if AUTO_CFG["max_score"] < 100 and meta.score_norm > AUTO_CFG["max_score"]:
            continue
        if AUTO_CFG["min_liq"] > 0 and meta.total_liquidity < AUTO_CFG["min_liq"]:
            continue
            
        # Advanced Safety Checks
        if AUTO_CFG.get("reject_freeze_auth", True) and getattr(meta, "has_freeze_auth", False):
            continue
        if AUTO_CFG.get("reject_mint_auth", True) and getattr(meta, "has_mint_auth", False):
            continue
        if AUTO_CFG.get("max_creator_pct", 100.0) < getattr(meta, "creator_pct", 0.0):
            continue
        if AUTO_CFG.get("max_top10_pct", 100.0) < getattr(meta, "top_10_holder_pct", 0.0):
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

        # ── Base scoring (40 pts max) ──
        score = 0.0
        score += min(ratio, 1.0) * 25.0
        score += min(total_txns / 50.0, 1.0) * 15.0

        # ── Price momentum (20 pts max) ──
        if rt.initial_price and rt.price_usd and rt.initial_price > 0:
            rise_pct = (rt.price_usd - rt.initial_price) / rt.initial_price * 100.0
            score += min(max(rise_pct, 0) / 50.0, 1.0) * 20.0

        # ── Buy velocity bonus (10 pts max) ──
        if rt.buy_count > 0:
            buy_velocity = rt.buy_count / max(total_txns, 1)
            score += min(buy_velocity, 1.0) * 10.0

        # ── Risk score bonus (10 pts max) ──
        if meta.score_norm > 0:
            score += max(0, (100.0 - meta.score_norm) / 100.0) * 10.0

        # ── Technical indicator scoring (30 pts max) ──
        if use_ta:
            prices = list(PRICE_HISTORY.get(mint, []))

            # RSI: prefer 30-65 range (not overbought, upward momentum)
            r = rsi(prices) if len(prices) >= 15 else None
            if r is not None:
                if 30.0 <= r <= 65.0:
                    score += 10.0  # Ideal buy zone
                elif r < 30.0:
                    score += 6.0   # Oversold bounce potential
                elif r <= 80.0:
                    score += 4.0   # Strong momentum, slightly elevated
                else:
                    score -= 5.0   # Overbought, penalise

            # MACD: positive histogram = bullish momentum (normalised by price)
            m = macd_hist(prices) if len(prices) >= 26 else None
            if m is not None and m > 0:
                current_price = prices[-1] if prices else 1.0
                norm_m = (m / max(current_price, 1e-12)) * 100.0
                score += min(norm_m * 2.0, 8.0)

            # Rate of change: recent momentum
            roc = rate_of_change(prices, period=6) if len(prices) >= 7 else None
            if roc is not None and roc > 0:
                score += min(roc / 10.0, 1.0) * 7.0

            # OBV trend from trade data: accumulation signal
            trades = list(TRADE_DEQUE.get(mint, []))
            if len(trades) >= 10:
                vols = [t[2] for t in trades]
                sides = [t[1] for t in trades]
                obv = obv_trend(vols, sides)
                if obv is not None and obv > 0:
                    score += min(obv, 1.0) * 5.0

        scored.append((mint, score))
    scored.sort(key=lambda x: x[1], reverse=True)
    return scored[:10]