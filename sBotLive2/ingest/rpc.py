from __future__ import annotations
import asyncio
import time
import random
import httpx
from core.config import RPC_URL, HTTP_TIMEOUT

_RPC_SEM = asyncio.Semaphore(4)
_RPC_RPS = 0.8
_RPC_RPS_MIN = 0.3
_RPC_RPS_MAX = 2.0
_RPC_NEXT = 0.0
_RPC_LOCK = asyncio.Lock()

_METHOD_GAP = {
    "getSignaturesForAddress": 6.0,
    "getTransaction": 0.6,
}
_METHOD_NEXT = {}

async def _rate_limit(method: str):
    global _RPC_NEXT
    gap = 1.0 / max(_RPC_RPS, 0.1)
    async with _RPC_LOCK:
        now = time.time()
        wait = max(0.0, _RPC_NEXT - now)
        if wait > 0:
            await asyncio.sleep(wait)
        _RPC_NEXT = max(_RPC_NEXT, now) + gap
    m_gap = _METHOD_GAP.get(method)
    if m_gap:
        nxt = _METHOD_NEXT.get(method, 0.0)
        now = time.time()
        if now < nxt:
            await asyncio.sleep(nxt - now)
        _METHOD_NEXT[method] = time.time() + m_gap

async def rpc_call(method: str, params: list) -> dict:
    global _RPC_RPS
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    async with _RPC_SEM:
        await _rate_limit(method)
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as http:
            r = await http.post(RPC_URL, json=payload)
            if r.status_code == 429:
                _RPC_RPS = max(_RPC_RPS_MIN, _RPC_RPS * 0.6)
                await asyncio.sleep(1.2 + random.random())
                r = await http.post(RPC_URL, json=payload)
            else:
                _RPC_RPS = min(_RPC_RPS_MAX, _RPC_RPS + 0.05)
            r.raise_for_status()
            return r.json()