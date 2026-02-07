from __future__ import annotations
import httpx
import asyncio
from typing import Dict, Any

from core.state import TOKENS_META
from core.utils import now_iso, is_valid_mint
from core.config import RUGCHECK_URL, HTTP_TIMEOUT
from core.logger import log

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
    tm.created_at = tm.created_at or now_iso()