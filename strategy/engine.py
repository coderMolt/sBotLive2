from __future__ import annotations
import asyncio
from core.logger import log
from strategy.auto_buy import auto_buy_scan
from strategy.exits import check_exits

TICK_INTERVAL = 2.0

async def strategy_tick_loop():
    while True:
        try:
            check_exits()
            auto_buy_scan()
        except Exception as e:
            log.warning("[engine] tick error: %s", e)
        await asyncio.sleep(TICK_INTERVAL)