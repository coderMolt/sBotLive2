from __future__ import annotations
"""
DexScreener enrichment service.

Fetches per-token market data from the free DexScreener API (no key required):
  - Market cap / FDV
  - 5-minute and 1-hour volume
  - 5-minute and 1-hour price change %
  - 5-minute and 1-hour buy/sell transaction counts
  - Pair age (seconds since creation)
  - Whether the token has migrated from pump.fun to Raydium (very bullish signal)
  - DexScreener pair URL (for quick manual inspection)

All fields are stored on TokenMeta so the entry scorer in auto_buy.py can use them.
"""

import asyncio
import time
import httpx
from typing import Dict, Any, Optional

from core.state import TOKENS_META
from core.config import DEXSCREENER_URL, HTTP_TIMEOUT
from core.logger import log

# ── Internal tracking ──────────────────────────────────────────────────────────
_DEX_ENRICHED: set = set()          # mints with fresh data
_DEX_FAILED: set = set()            # mints that consistently fail
_DEX_LAST_FETCH: Dict[str, float] = {}  # mint → timestamp of last fetch

DEX_REFRESH_SEC = 30.0              # Re-fetch DEX data this often for active tokens
DEX_BATCH_DELAY = 1.0               # Seconds between requests (free tier rate limit)


async def dexscreener_fetch(mint: str) -> Optional[Dict[str, Any]]:
    """
    Fetch the best Solana pair for this mint from DexScreener.
    Returns the highest-liquidity pair dict, or None on failure.
    """
    url = DEXSCREENER_URL.format(mint=mint)
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as http:
        for attempt in range(3):
            try:
                r = await http.get(url)
                if r.status_code == 429:
                    await asyncio.sleep(2.0 * (attempt + 1))
                    continue
                if r.status_code != 200:
                    return None
                js = r.json()
                pairs = js.get("pairs") or []

                # Filter to Solana pairs only
                sol_pairs = [p for p in pairs if p.get("chainId") == "solana"]
                if not sol_pairs:
                    return None

                # Prefer Raydium, then any Solana DEX; pick highest liquidity
                raydium = [p for p in sol_pairs if p.get("dexId") == "raydium"]
                candidates = raydium if raydium else sol_pairs
                best = max(candidates, key=lambda p: float(
                    (p.get("liquidity") or {}).get("usd") or 0
                ))
                return best

            except httpx.TimeoutException:
                await asyncio.sleep(1.5)
            except Exception as e:
                log.debug("[dex] fetch error for %s: %s", mint[:8], e)
                return None
    return None


def update_meta_from_dexscreener(mint: str, pair: Dict[str, Any]):
    """Apply DexScreener pair data to TokenMeta."""
    meta = TOKENS_META.get(mint)
    if not meta:
        return

    now = time.time()

    # Market cap (prefer marketCap, fall back to fdv)
    mc = pair.get("marketCap") or pair.get("fdv") or 0
    if mc:
        meta.market_cap = float(mc)

    # Liquidity (overrides Rugcheck if better)
    liq = (pair.get("liquidity") or {}).get("usd") or 0
    if liq:
        meta.total_liquidity = float(liq)

    # Volume
    vol = pair.get("volume") or {}
    meta.volume_5m = float(vol.get("m5") or 0)
    meta.volume_1h = float(vol.get("h1") or 0)

    # Price change %
    pc = pair.get("priceChange") or {}
    meta.price_change_5m = float(pc.get("m5") or 0)
    meta.price_change_1h = float(pc.get("h1") or 0)

    # Transaction counts
    txns = pair.get("txns") or {}
    m5 = txns.get("m5") or {}
    h1 = txns.get("h1") or {}
    meta.buys_5m  = int(m5.get("buys")  or 0)
    meta.sells_5m = int(m5.get("sells") or 0)
    meta.buys_1h  = int(h1.get("buys")  or 0)
    meta.sells_1h = int(h1.get("sells") or 0)

    # Pair age
    created_ts_ms = pair.get("pairCreatedAt") or 0
    if created_ts_ms:
        meta.pair_age_sec = now - (created_ts_ms / 1000.0)

    # Migration detection: Raydium pair AND base token came from pump.fun
    base_addr = (pair.get("baseToken") or {}).get("address", "")
    dex_id    = pair.get("dexId", "")
    pair_url  = pair.get("url", "")
    if dex_id == "raydium" and "pump" in pair_url.lower():
        meta.is_migrated = True

    # Pair URL for dashboard/logging
    if pair_url:
        meta.dex_pair_url = pair_url

    # Name/symbol fallback (if Rugcheck didn't get them)
    base_token = pair.get("baseToken") or {}
    if meta.name == "Unknown" and base_token.get("name"):
        meta.name = base_token["name"]
    if not meta.symbol and base_token.get("symbol"):
        meta.symbol = base_token["symbol"]

    meta.dex_enriched = True
    log.info(
        "[dex] %s (%s) mc=$%.0f liq=$%.0f vol5m=$%.0f pc5m=%.1f%% pc1h=%.1f%% "
        "buys5m=%d age=%ds%s",
        mint[:8], meta.symbol,
        meta.market_cap, meta.total_liquidity,
        meta.volume_5m, meta.price_change_5m, meta.price_change_1h,
        meta.buys_5m, int(meta.pair_age_sec),
        " [MIGRATED]" if meta.is_migrated else ""
    )


async def dexscreener_enrichment_loop():
    """
    Background task: enrich/refresh DexScreener data for all known tokens.
    - Priority: open positions and recently active tokens first.
    - Refreshes active tokens every DEX_REFRESH_SEC seconds.
    - Rate limited with DEX_BATCH_DELAY between requests.
    """
    from services.broker import BROKER

    while True:
        try:
            now = time.time()
            meta_snap = dict(TOKENS_META)

            # Build priority queue: open positions first, then unenriched, then stale
            open_mints = {m for m, u in BROKER.pos_units.items() if u > 1e-12}

            queue = []
            for mint in meta_snap:
                if mint in _DEX_FAILED:
                    continue
                last = _DEX_LAST_FETCH.get(mint, 0.0)
                in_pos = mint in open_mints
                # Open positions: refresh every DEX_REFRESH_SEC
                if in_pos and (now - last) >= DEX_REFRESH_SEC:
                    queue.insert(0, mint)          # front of queue
                # Unenriched tokens: always fetch
                elif not TOKENS_META[mint].dex_enriched and (now - last) >= 10.0:
                    queue.append(mint)
                # Enriched but stale (60s): refresh
                elif TOKENS_META[mint].dex_enriched and (now - last) >= 60.0:
                    queue.append(mint)

            processed = 0
            for mint in queue:
                if processed >= 5:   # Max 5 per loop cycle
                    break
                pair = await dexscreener_fetch(mint)
                _DEX_LAST_FETCH[mint] = time.time()
                if pair:
                    update_meta_from_dexscreener(mint, pair)
                    _DEX_ENRICHED.add(mint)
                else:
                    # Don't permanently fail — DexScreener may not list very new tokens yet
                    pass
                processed += 1
                await asyncio.sleep(DEX_BATCH_DELAY)

        except Exception as e:
            log.warning("[dex] loop error: %s", e)

        await asyncio.sleep(3.0)
