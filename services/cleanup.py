from __future__ import annotations
import asyncio
import time
from core.state import TOKENS_META, TOKENS_RT, PRICE_HISTORY, TRADE_DEQUE
from core.utils import iso_to_ts
from core.config import CLEANUP_INTERVAL_SEC, STALE_TOKEN_AGE_SEC
from core.logger import log

async def background_cleanup_task():
    while True:
        try:
            now = time.time()
            cutoff = now - STALE_TOKEN_AGE_SEC
            stale = []
            # Snapshot to avoid dict-changed-size errors
            rt_snap = dict(TOKENS_RT)
            for mint, rt in rt_snap.items():
                if rt.in_position:
                    continue
                ts = iso_to_ts(rt.updated_at) if rt.updated_at else 0.0
                if ts > 0 and ts < cutoff:
                    stale.append(mint)
            for m in stale:
                TOKENS_META.pop(m, None)
                TOKENS_RT.pop(m, None)
                PRICE_HISTORY.pop(m, None)
                TRADE_DEQUE.pop(m, None)
            if stale:
                log.info("[cleanup] removed %d stale tokens", len(stale))
        except Exception as e:
            log.warning("[cleanup] error: %s", e)
        await asyncio.sleep(CLEANUP_INTERVAL_SEC)