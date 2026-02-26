from __future__ import annotations
import httpx
import asyncio
from typing import Dict, Any

from core.state import TOKENS_META
from core.utils import now_iso, is_valid_mint
from core.config import RUGCHECK_URL, HTTP_TIMEOUT
from core.logger import log

async def pre_buy_check(mint: str, max_score: float = 100.0, min_liq: float = 0.0) -> tuple:
    """
    Investigate a token's safety BEFORE buying.  Fetches rugcheck data
    if not already cached, then gates on risk-score and liquidity.
    Returns (is_safe: bool, reason: str).
    """
    meta = TOKENS_META.get(mint)
    if not meta:
        return False, "no_metadata"

    # Fetch rugcheck data if not yet enriched
    if meta.name == "Unknown":
        rep = await rugcheck_report(mint)
        if rep:
            update_meta_from_rugcheck(mint, rep)
            meta = TOKENS_META.get(mint)
            if not meta:
                return False, "meta_lost"

    # Gate: risk score (lower is safer; reject if above threshold)
    if meta.score_norm > 0 and max_score < 100 and meta.score_norm > max_score:
        log.info("[safety] REJECT %s — score %.0f > %.0f",
                 mint[:8], meta.score_norm, max_score)
        return False, f"risky_score({meta.score_norm:.0f}>{max_score:.0f})"

    # Gate: minimum liquidity
    if min_liq > 0 and meta.total_liquidity < min_liq:
        log.info("[safety] REJECT %s — liq $%.0f < $%.0f",
                 mint[:8], meta.total_liquidity, min_liq)
        return False, f"low_liq(${meta.total_liquidity:.0f}<${min_liq:.0f})"

    return True, "ok"


async def rugcheck_report(mint: str) -> Dict[str, Any]:
    if not is_valid_mint(mint):
        log.debug("[rugcheck] skipping invalid mint: %s", mint[:12])
        return {}

    url = f"{RUGCHECK_URL}/{mint}/report"
    async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as http:
        for attempt in range(3):
            try:
                r = await http.get(url)
                if r.status_code == 400:
                    log.debug("[rugcheck] 400 for %s — invalid mint on API side", mint[:8])
                    return {}
                if r.status_code == 429:
                    await asyncio.sleep(2.0 * (attempt + 1))
                    continue
                if r.status_code == 404:
                    return {}
                r.raise_for_status()
                return r.json()
            except httpx.HTTPStatusError:
                return {}
            except Exception:
                await asyncio.sleep(1.5)
    return {}

def update_meta_from_rugcheck(mint: str, rep: Dict[str, Any]):
    if not rep:
        return
    token_meta = rep.get("tokenMeta") or {}
    score = float(rep.get("score_normalised") or rep.get("score") or 0)
    liq = float(rep.get("totalMarketLiquidity") or rep.get("totalLiquidity") or 0)

    tm = TOKENS_META.get(mint)
    if not tm:
        return

    name = token_meta.get("name") or ""
    symbol = token_meta.get("symbol") or ""

    if name and name != "null":
        tm.name = name
    if symbol and symbol != "null":
        tm.symbol = symbol
    if score > 0:
        tm.score_norm = score
    if liq > 0:
        tm.total_liquidity = liq
    
    # Parse advanced risks
    risks = rep.get("risks") or []
    for r in risks:
        r_name = r.get("name", "")
        r_val = r.get("value", "")
        if r_name == "Freeze Authority still enabled":
            tm.has_freeze_auth = True
        if r_name == "Mint Authority still enabled":
            tm.has_mint_auth = True
            
    # Parse holder distribution
    top_holders = rep.get("topHolders") or []
    creator_addr = rep.get("creator") or ""
    
    top_10_pct = 0.0
    creator_pct = 0.0
    
    for i, h in enumerate(top_holders):
        pct = float(h.get("pct", 0.0))
        addr = h.get("address", "")
        
        # Skip known pools (Raydium, Pump) from concentration calculation
        if "raydium" not in addr.lower() and "pump" not in addr.lower():
            if i < 10:
                top_10_pct += pct
                
        if addr == creator_addr:
            creator_pct = pct
            
    tm.top_10_holder_pct = top_10_pct
    tm.creator_pct = creator_pct

    tm.created_at = tm.created_at or now_iso()

    # LP lock percentage — higher = safer from rug
    markets = rep.get("markets") or []
    total_lp = 0.0
    locked_lp = 0.0
    for mkt in markets:
        lp = mkt.get("lp") or {}
        total_lp  += float(lp.get("lpCurrentSupply") or 0)
        locked_lp += float(lp.get("lpLockedPct") or 0)
    if total_lp > 0 or locked_lp > 0:
        # rugcheck sometimes returns the pct directly per market
        lp_pcts = [float((m.get("lp") or {}).get("lpLockedPct") or 0) for m in markets]
        if lp_pcts:
            tm.lp_locked_pct = float(max(lp_pcts))