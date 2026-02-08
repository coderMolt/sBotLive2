from __future__ import annotations
import asyncio
import time
import httpx

from core.state import TOKENS_RT, PRICE_HISTORY, SOL_USD, TOKENS_META
from core.models import TokenRuntime
from core.utils import now_iso, normalize_mint, iso_to_ts
from core.events import emit_event
from core.logger import log
from core.config import RAY_PRICE_URL, JUP_PRICE_URL, COINGECKO_SOL_URL, HTTP_TIMEOUT, PRICE_POLL_SEC, SOL_USD_POLL_SEC
from services.broker import BROKER

def _push_price(mint: str, price: float, source: str):
    rt = TOKENS_RT.setdefault(mint, TokenRuntime())
    rt.price_usd = float(price)
    rt.updated_at = now_iso()
    rt.last_source = source
    if rt.initial_price is None:
        rt.initial_price = float(price)
    PRICE_HISTORY[mint].append(float(price))

async def sol_usd_refresher():
    while True:
        try:
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as http:
                r = await http.get(COINGECKO_SOL_URL)
                if r.status_code == 200:
                    px = r.json().get("solana", {}).get("usd")
                    if px:
                        SOL_USD["value"] = float(px)
                        SOL_USD["ts"] = time.time()
                        log.info("[sol_usd] $%.2f", SOL_USD["value"])
        except Exception as e:
            log.warning("[sol_usd] error: %s", e)
        await asyncio.sleep(SOL_USD_POLL_SEC)


def _price_universe(max_total: int = 20) -> list:
    """
    Build a prioritised list of mints to poll prices for.
    Priority: open positions > recently active > everything else.
    Capped to avoid rate limits on free APIs.
    """
    priority = set()
    # 1. Open positions (always poll)
    for m, u in BROKER.pos_units.items():
        if u > 1e-12:
            priority.add(m)

    # 2. Recently updated tokens with trades
    now = time.time()
    candidates = []
    for m, rt in TOKENS_RT.items():
        if m in priority:
            continue
        if not rt.has_live_trades:
            continue
        ts = iso_to_ts(rt.updated_at) if rt.updated_at else 0.0
        # Only poll if updated in last 5 minutes
        if ts > 0 and (now - ts) < 300:
            candidates.append((m, ts))

    candidates.sort(key=lambda x: x[1], reverse=True)
    remaining = max(0, max_total - len(priority))
    for m, _ in candidates[:remaining]:
        priority.add(m)

    return list(priority)


async def _fetch_price(http: httpx.AsyncClient, url_template: str, mint: str):
    """Fetch price from a single API. Returns float or None."""
    try:
        nm = normalize_mint(mint)
        url = url_template.format(mint=nm)
        r = await http.get(url, timeout=HTTP_TIMEOUT)
        if r.status_code != 200:
            return None
        js = r.json()

        # Jupiter V3: {mint: {price/usdPrice}}
        if isinstance(js, dict) and "data" not in js:
            ent = js.get(nm) or js.get(mint)
            if isinstance(ent, dict):
                v = ent.get("price") or ent.get("usdPrice")
                if v not in (None, "", "NaN"):
                    return float(v)

        # Jupiter V2 / Raydium: nested under data
        if isinstance(js, dict):
            data = js.get("data")
            if isinstance(data, dict):
                ent = data.get(nm) or data.get(mint)
                if isinstance(ent, dict):
                    v = ent.get("price") or ent.get("usdPrice")
                    if v not in (None, "", "NaN"):
                        return float(v)
                if "price" in data and not ent:
                    v = data.get("price")
                    if v not in (None, "", "NaN"):
                        return float(v)
        return None
    except Exception:
        return None


async def raydium_price_poller():
    while True:
        try:
            mints = _price_universe(max_total=10)
            if not mints:
                await asyncio.sleep(PRICE_POLL_SEC)
                continue
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as http:
                for mint in mints:
                    price = await _fetch_price(http, RAY_PRICE_URL, mint)
                    if price is not None and price > 0:
                        _push_price(mint, price, "raydium")
                    # Small delay between requests to avoid rate limits
                    await asyncio.sleep(0.5)
        except Exception as e:
            log.warning("[raydium] error: %s", e)
        await asyncio.sleep(PRICE_POLL_SEC)


async def jupiter_price_poller():
    while True:
        try:
            mints = _price_universe(max_total=10)
            if not mints:
                await asyncio.sleep(PRICE_POLL_SEC + 2.0)
                continue
            async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as http:
                for mint in mints:
                    price = await _fetch_price(http, JUP_PRICE_URL, mint)
                    if price is not None and price > 0:
                        _push_price(mint, price, "jupiter")
                    await asyncio.sleep(0.5)
        except Exception as e:
            log.warning("[jupiter] error: %s", e)
        await asyncio.sleep(PRICE_POLL_SEC + 2.0)