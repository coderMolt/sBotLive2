from __future__ import annotations
import asyncio
from core.logger import log

async def logs_hub():
    """
    Disabled by default — PumpPortal already provides discovery.
    The free Solana RPC (api.mainnet-beta.solana.com) rate-limits
    getTransaction calls aggressively, causing 429 storms.
    
    Set env ENABLE_LOGS_WS=1 to re-enable if you have a paid RPC.
    """
    import os
    if os.getenv("ENABLE_LOGS_WS", "0") != "1":
        log.info("[logs_ws] disabled (PumpPortal handles discovery). Set ENABLE_LOGS_WS=1 to enable.")
        while True:
            await asyncio.sleep(3600)

    # Original implementation only runs with paid RPC
    import json
    import ssl
    import websockets
    from core.state import SEEN_SIGS
    from core.config import WS_URL, PUMP_PROGRAM_ID
    from ingest.rpc import rpc_call

    async def get_mint_from_tx(sig: str):
        try:
            res = await rpc_call("getTransaction", [sig, {"encoding": "jsonParsed", "commitment": "confirmed"}])
            tx = (res or {}).get("result")
            if not tx:
                return None
            instrs = tx.get("transaction", {}).get("message", {}).get("instructions", []) or []
            for ix in instrs:
                if ix.get("program") in {"spl-token", "spl-token-2022"}:
                    p = ix.get("parsed", {}) or {}
                    if p.get("type") in {"initializeMint", "initializeMint2"}:
                        return p.get("info", {}).get("mint")
            return None
        except Exception:
            return None

    backoff = 1.0
    while True:
        try:
            async with websockets.connect(WS_URL, ping_interval=20, ping_timeout=20) as ws:
                sub = {"jsonrpc": "2.0", "id": 1, "method": "logsSubscribe",
                       "params": [{"mentions": [PUMP_PROGRAM_ID]}, {"commitment": "confirmed"}]}
                await ws.send(json.dumps(sub))
                log.info("[logs_ws] subscribed to %s", PUMP_PROGRAM_ID[:8])
                while True:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=30.0)
                    except asyncio.TimeoutError:
                        await ws.ping()
                        continue
                    msg = json.loads(raw)
                    if msg.get("method") != "logsNotification":
                        continue
                    sig = msg["params"]["result"]["value"].get("signature")
                    if not sig or sig in SEEN_SIGS:
                        continue
                    SEEN_SIGS.add(sig)
                    await get_mint_from_tx(sig)
            backoff = 1.0
        except Exception as e:
            log.warning("[logs_ws] error: %s", e)
            await asyncio.sleep(min(30.0, backoff))
            backoff = min(backoff * 1.7, 30.0)