from __future__ import annotations
import asyncio
import os
from core.logger import log

async def poll_hub():
    """
    Disabled by default — PumpPortal handles discovery.
    Set env ENABLE_POLL_FALLBACK=1 to enable (requires paid RPC).
    """
    if os.getenv("ENABLE_POLL_FALLBACK", "0") != "1":
        log.info("[poller] disabled (PumpPortal handles discovery). Set ENABLE_POLL_FALLBACK=1 to enable.")
        while True:
            await asyncio.sleep(3600)

    from ingest.rpc import rpc_call
    from core.config import PUMP_PROGRAM_ID, POLL_FALLBACK_SEC

    while True:
        try:
            await rpc_call("getSignaturesForAddress", [PUMP_PROGRAM_ID, {"limit": 20}])
        except Exception as e:
            log.warning("[poller] error: %s", e)
        await asyncio.sleep(POLL_FALLBACK_SEC)