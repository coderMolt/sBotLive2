from __future__ import annotations
import asyncio
from collections import deque

from core.state import TOKENS_META
from core.utils import is_valid_mint
from core.logger import log
from services.safety import rugcheck_report, update_meta_from_rugcheck

_ENRICHED: set = set()
_FAILED: set = set()
_QUEUE: deque = deque(maxlen=200)

async def enrichment_loop():
    """
    Background task: enrich newly discovered tokens with rugcheck data
    (name, symbol, score, liquidity). Processes up to 3 per cycle,
    with 2s gap between calls to avoid rate limits.
    """
    while True:
        try:
            # Find un-enriched tokens
            for mint, meta in list(TOKENS_META.items()):
                if mint in _ENRICHED or mint in _FAILED:
                    continue
                if meta.name != "Unknown" and meta.score_norm > 0:
                    _ENRICHED.add(mint)
                    continue
                # Validate mint before queueing
                if not is_valid_mint(mint):
                    log.warning("[enrich] invalid mint skipped: %s (%d chars)", mint[:12], len(mint))
                    _FAILED.add(mint)
                    continue
                if mint not in [m for m in _QUEUE]:
                    _QUEUE.append(mint)

            processed = 0
            while _QUEUE and processed < 3:
                mint = _QUEUE.popleft()
                if mint in _ENRICHED or mint in _FAILED:
                    continue
                if not is_valid_mint(mint):
                    _FAILED.add(mint)
                    continue
                try:
                    rep = await rugcheck_report(mint)
                    if rep and rep.get("tokenMeta"):
                        update_meta_from_rugcheck(mint, rep)
                        _ENRICHED.add(mint)
                        meta = TOKENS_META.get(mint)
                        if meta:
                            log.info("[enrich] %s → %s (%s) score=%.0f liq=$%.0f",
                                     mint[:8], meta.name, meta.symbol, meta.score_norm, meta.total_liquidity)
                    elif rep and not rep.get("tokenMeta"):
                        # API returned but no metadata — skip permanently
                        _FAILED.add(mint)
                        log.debug("[enrich] %s no metadata returned", mint[:8])
                    else:
                        # Empty response / error — retry later
                        _QUEUE.append(mint)
                    processed += 1
                    await asyncio.sleep(2.5)
                except Exception as e:
                    log.warning("[enrich] %s error: %s", mint[:8], e)
                    await asyncio.sleep(3.0)

        except Exception as e:
            log.warning("[enrich] loop error: %s", e)

        await asyncio.sleep(5.0)