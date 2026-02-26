from __future__ import annotations
import asyncio
import time
from typing import List
from core.state import TOKENS_META, TOKENS_RT, PRICE_HISTORY, TRADE_DEQUE
from core.utils import now_iso
from core.logger import log
from core.ta import rsi, macd_hist, rate_of_change, obv_trend, bollinger, vwap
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
    "re_entry_cooldown": 300.0,
    "pre_buy_safety": True,
    "max_creator_pct": 10.0,
    "max_top10_pct": 40.0,
    "reject_freeze_auth": True,
    "reject_mint_auth": True,
    # ── DexScreener gates (0 = disabled) ──────────────────────────────────
    "min_market_cap": 0.0,           # Reject tokens below this MC in USD
    "max_market_cap": 0.0,           # Reject tokens above this MC (0 = no limit)
    "min_volume_5m": 0.0,            # Reject if 5-minute volume below this USD
    "min_price_change_5m": 0.0,      # Reject if not rising fast enough in 5m
    "max_pair_age_min": 0.0,         # Reject pairs older than N minutes (0 = no limit)
    "require_dex_enriched": False,   # If True, skip tokens without DexScreener data
}

_LAST_BUY_TS: float = 0.0
_BOUGHT_TIMES: dict = {}
_LIVE_BUY_IN_FLIGHT: set = set()  # mints currently mid-buy — prevents double-fire between scan ticks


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
    if not candidates:
        # Log periodically (every 60s) so the user knows the bot is alive but finding nothing
        if not hasattr(auto_buy_scan, "_last_empty_log") or (now - auto_buy_scan._last_empty_log) > 60:
            auto_buy_scan._last_empty_log = now
            from core.state import TOKENS_META
            log.info("[auto_buy] scan: 0 candidates from %d tracked tokens — check /debug/scan for gate breakdown",
                     len(TOKENS_META))
        return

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

        from strategy.sniper import LIVE_MODE
        from services.wallet import WALLET_STATE
        from core.state import SOL_USD

        # Use real wallet balance as capital base when in live mode
        if LIVE_MODE.get("enabled") and WALLET_STATE.get("connected"):
            sol_price  = float(SOL_USD.get("value") or 0)
            sol_bal    = float(WALLET_STATE.get("sol_balance") or 0)
            capital_base = sol_bal * sol_price
        else:
            capital_base = BROKER.capital

        if capital_base <= 0:
            log.warning("[auto_buy] capital_base=0, skipping buy")
            continue

        notional = capital_base * min(base_risk * risk_mult, base_risk * 3.0)  # cap at 3× base, not absolute 15%
        ok_gate, reason = risk_gate(notional)
        if not ok_gate:
            log.debug("[auto_buy] risk_gate blocked %s: %s", mint[:8], reason)
            continue

        price = rt.price_usd

        if LIVE_MODE.get("enabled") and WALLET_STATE.get("connected") and WALLET_STATE.get("mode") == "full":
            # Live buy — run pre-buy safety check then execute on-chain
            try:
                from services.live_exec import live_buy_jupiter
                from services.safety import pre_buy_check
                from core.config import PRE_BUY_MAX_SCORE, PRE_BUY_MIN_LIQ
                loop = asyncio.get_event_loop()

                # Guard against double-fire: mark in_position synchronously NOW,
                # before the async task completes, so the next scan tick skips this mint.
                if mint in _LIVE_BUY_IN_FLIGHT:
                    continue
                _LIVE_BUY_IN_FLIGHT.add(mint)
                rt.in_position = True  # optimistic lock — rolled back on failure below

                async def _do_live_buy(m=mint, n=notional, p=price, r=rt, s=score):
                    try:
                        # Safety gate — runs rugcheck if token not yet enriched
                        safe, reason = await pre_buy_check(m, max_score=PRE_BUY_MAX_SCORE, min_liq=PRE_BUY_MIN_LIQ)
                        if not safe:
                            log.info("[auto_buy] BLOCKED %s safety=%s", m[:8], reason)
                            r.in_position = False  # rollback optimistic lock
                            return
                        ok, entry, sig = await live_buy_jupiter(m, n)
                        if ok:
                            entry = entry or p
                            r.entry_price = entry
                            r.position_units = n / max(entry, 1e-12)
                            r.pos_open_ts = now_iso()
                            r.trailing_high = entry
                            r.partial_sold = False
                            BROKER.buy(m, entry, n)
                            _BOUGHT_TIMES[m] = time.time()
                            log.info("[auto_buy] LIVE BUY %s @ $%.10f notional=$%.2f score=%.1f sig=%s",
                                     m[:6], entry, n, s, (sig or '')[:12])
                        else:
                            r.in_position = False  # rollback on failed tx
                            log.warning("[auto_buy] LIVE BUY FAILED %s: %s", m[:8], sig)
                    finally:
                        _LIVE_BUY_IN_FLIGHT.discard(m)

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
                log.info("[auto_buy] PAPER BUY %s @ $%.10f notional=$%.2f (score=%.2f)", mint[:6], price, notional, score)

    if bought > 0:
        _LAST_BUY_TS = time.time()


def _rank_candidates() -> List[tuple]:
    scored = []
    meta_snap = dict(TOKENS_META)
    use_ta = AUTO_CFG.get("use_indicators", True)

    # Gate counters for /debug/scan diagnostics
    g = {"total": 0, "in_position": 0, "re_entry_cd": 0, "only_creates": 0,
         "freeze_auth": 0, "mint_auth": 0, "creator_pct": 0, "top10_pct": 0,
         "dex_gates": 0, "min_txns": 0, "buy_ratio": 0, "price_rise": 0,
         "passed": 0}

    for mint, meta in meta_snap.items():
        g["total"] += 1
        rt = TOKENS_RT.get(mint)
        if not rt or not rt.price_usd:
            continue
        if rt.in_position:
            g["in_position"] += 1
            continue
        last_buy = _BOUGHT_TIMES.get(mint, 0.0)
        if last_buy > 0 and (time.time() - last_buy) < AUTO_CFG["re_entry_cooldown"]:
            g["re_entry_cd"] += 1
            continue
        if AUTO_CFG["only_creates"] and not meta.is_create:
            g["only_creates"] += 1
            continue
        # NOTE: removed name=="Unknown" pre-filter — safety is now checked at buy time
        # via pre_buy_check() in _do_live_buy, so enrichment lag no longer blocks all trades
        if AUTO_CFG["max_score"] < 100 and meta.score_norm > 0 and meta.score_norm > AUTO_CFG["max_score"]:
            continue
        if AUTO_CFG["min_liq"] > 0 and meta.total_liquidity > 0 and meta.total_liquidity < AUTO_CFG["min_liq"]:
            continue

        # Advanced safety checks (only apply when data is populated)
        if AUTO_CFG.get("reject_freeze_auth", True) and getattr(meta, "has_freeze_auth", False):
            g["freeze_auth"] += 1
            continue
        if AUTO_CFG.get("reject_mint_auth", True) and getattr(meta, "has_mint_auth", False):
            g["mint_auth"] += 1
            continue
        if AUTO_CFG.get("max_creator_pct", 100.0) < getattr(meta, "creator_pct", 0.0):
            g["creator_pct"] += 1
            continue
        if AUTO_CFG.get("max_top10_pct", 100.0) < getattr(meta, "top_10_holder_pct", 0.0):
            g["top10_pct"] += 1
            continue

        # ── DexScreener gates ──────────────────────────────────────────────
        if AUTO_CFG.get("require_dex_enriched") and not meta.dex_enriched:
            g["dex_gates"] += 1
            continue
        if meta.dex_enriched:
            min_mc = AUTO_CFG.get("min_market_cap", 0.0)
            max_mc = AUTO_CFG.get("max_market_cap", 0.0)
            if min_mc > 0 and meta.market_cap < min_mc:
                g["dex_gates"] += 1; continue
            if max_mc > 0 and meta.market_cap > max_mc:
                g["dex_gates"] += 1; continue
            min_vol5 = AUTO_CFG.get("min_volume_5m", 0.0)
            if min_vol5 > 0 and meta.volume_5m < min_vol5:
                g["dex_gates"] += 1; continue
            min_pc5 = AUTO_CFG.get("min_price_change_5m", 0.0)
            if min_pc5 > 0 and meta.price_change_5m < min_pc5:
                g["dex_gates"] += 1; continue
            max_age = AUTO_CFG.get("max_pair_age_min", 0.0)
            if max_age > 0 and meta.pair_age_sec > (max_age * 60):
                g["dex_gates"] += 1; continue

        total_txns = (rt.buy_count or 0) + (rt.sell_count or 0)
        if total_txns < AUTO_CFG["min_buy_count"]:
            g["min_txns"] += 1
            continue
        ratio = rt.buy_ratio or 0.0
        if ratio < AUTO_CFG["min_buy_ratio"]:
            g["buy_ratio"] += 1
            continue
        if AUTO_CFG["min_price_rise_pct"] > 0:
            if rt.initial_price and rt.price_usd and rt.initial_price > 0:
                rise = (rt.price_usd - rt.initial_price) / rt.initial_price * 100.0
                if rise < AUTO_CFG["min_price_rise_pct"]:
                    g["price_rise"] += 1
                    continue
            # If initial_price is missing (bot started after token launched),
            # don't permanently block — let scoring penalise it instead

        g["passed"] += 1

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

        # ── DexScreener signals (45 pts max) ───────────────────────────────
        if meta.dex_enriched:

            # Market cap sweet spot: $20k–$500k = early opportunity, not already pumped
            # <$20k: too thin/risky; >$2M: likely already topped
            mc = meta.market_cap
            if 20_000 <= mc <= 100_000:
                score += 15.0   # Very early, high upside
            elif 100_000 < mc <= 500_000:
                score += 10.0   # Early mid-stage
            elif 500_000 < mc <= 2_000_000:
                score += 4.0    # Still ok but most gains may be in
            elif mc > 2_000_000:
                score -= 5.0    # Late entry — likely near peak

            # Volume/MC ratio (5m): high = token is actively being traded right now
            # A ratio >0.05 means 5%+ of market cap changed hands in 5 minutes
            if mc > 0 and meta.volume_5m > 0:
                vmr = meta.volume_5m / mc
                score += min(vmr / 0.05, 1.0) * 12.0

            # 5-minute price momentum acceleration
            # Strong recent candle (> +5% in 5m) = momentum entering
            pc5 = meta.price_change_5m
            if pc5 >= 20.0:
                score += 10.0
            elif pc5 >= 10.0:
                score += 7.0
            elif pc5 >= 5.0:
                score += 4.0
            elif pc5 <= -10.0:
                score -= 6.0    # Dumping in the last 5 minutes — avoid

            # 5-minute buy/sell ratio from DexScreener (more accurate than on-chain count)
            total_5m = meta.buys_5m + meta.sells_5m
            if total_5m >= 5:
                dex_ratio_5m = meta.buys_5m / total_5m
                score += min(dex_ratio_5m, 1.0) * 8.0

            # Migration bonus: pump.fun → Raydium is a major legitimacy/momentum signal
            if meta.is_migrated:
                score += 8.0

            # LP lock safety bonus
            if meta.lp_locked_pct >= 80.0:
                score += 5.0
            elif meta.lp_locked_pct >= 50.0:
                score += 3.0

            # Pair age: very fresh pairs (<5 min) are high risk; 5–30 min is ideal window
            age_min = meta.pair_age_sec / 60.0
            if 5.0 <= age_min <= 30.0:
                score += 5.0    # Ideal entry window
            elif age_min < 5.0:
                score -= 3.0    # Too fresh — price discovery not settled
            elif age_min > 120.0:
                score -= 2.0    # Very old pair — momentum likely over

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

            # Bollinger Band breakout: price above upper band = confirmed breakout
            lo, mid, hi = bollinger(prices) if len(prices) >= 20 else (None, None, None)
            if hi is not None and prices[-1] > hi:
                score += 8.0   # Breakout above upper band — strong momentum
            elif lo is not None and prices[-1] < lo:
                score -= 3.0   # Below lower band — distributing, avoid

            # VWAP: pair recent price history with trade volumes (sol amounts as proxy)
            # TRADE_DEQUE entries are (timestamp_str, side_str, sol_amount_float)
            # Use PRICE_HISTORY aligned to last N trades for the price side
            if len(trades) >= 5 and len(prices) >= 5:
                n = min(len(trades), len(prices))
                trade_prices = prices[-n:]          # float prices from PRICE_HISTORY
                trade_vols   = [t[2] for t in trades[-n:]]  # sol amounts as volume proxy
                vw = vwap(trade_prices, trade_vols)
                if vw and rt.price_usd > vw * 1.01:
                    score += 6.0   # Above VWAP — bullish accumulation
                elif vw and rt.price_usd < vw * 0.99:
                    score -= 4.0   # Below VWAP — distribution phase, penalise

        scored.append((mint, score))
    scored.sort(key=lambda x: x[1], reverse=True)

    # Store for /debug/scan endpoint
    global _LAST_GATE_COUNTS, _LAST_GATE_LOG
    _LAST_GATE_COUNTS = dict(g)

    # Log gate breakdown every 2 minutes so you can see why nothing passes
    if (time.time() - _LAST_GATE_LOG) > 120:
        _LAST_GATE_LOG = time.time()
        log.info(
            "[scan] %d tokens | no_price=%d in_pos=%d min_txns=%d buy_ratio=%d "
            "price_rise=%d dex=%d freeze=%d mint_auth=%d creator=%d top10=%d | passed=%d",
            g["total"], g.get("no_price", 0), g["in_position"], g["min_txns"],
            g["buy_ratio"], g["price_rise"], g["dex_gates"],
            g["freeze_auth"], g["mint_auth"], g["creator_pct"], g["top10_pct"],
            g["passed"],
        )

    return scored[:10]

# Expose gate counts for /debug/scan
_LAST_GATE_COUNTS: dict = {}
_LAST_GATE_LOG: float = 0.0