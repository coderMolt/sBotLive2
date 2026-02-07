from __future__ import annotations
import asyncio
import json
import time
import websockets

from core.state import TOKENS_META, TOKENS_RT, PRICE_HISTORY, SEEN_MINTS, SOL_USD, TRADE_DEQUE
from core.models import TokenMeta, TokenRuntime
from core.utils import now_iso, normalize_mint
from core.events import emit_event
from core.logger import log
from core.config import PUMPPORTAL_WS
from strategy.sniper import process_mint

PUMP_KEYS: set[str] = set()
PUMP_SUB_Q: asyncio.Queue = asyncio.Queue()

EXCLUDED_TOKEN = "So11111111111111111111111111111111111111112"


async def _pumpportal_manager(ws):
    while True:
        op, mint = await PUMP_SUB_Q.get()
        try:
            if op == "sub" and mint not in PUMP_KEYS:
                PUMP_KEYS.add(mint)
                await ws.send(json.dumps({"method": "subscribeTokenTrade", "keys": [mint]}))
                log.debug("[pumpportal] SUB %s (total=%d)", mint[:8], len(PUMP_KEYS))
            if op == "unsub" and mint in PUMP_KEYS:
                PUMP_KEYS.discard(mint)
                await ws.send(json.dumps({"method": "unsubscribeTokenTrade", "keys": [mint]}))
        except Exception as e:
            log.warning("[pumpportal] sub/unsub error: %s", e)


def start_stream(mint: str):
    if not mint or mint == EXCLUDED_TOKEN:
        return
    try:
        PUMP_SUB_Q.put_nowait(("sub", mint))
    except Exception:
        pass


async def _pumpportal_reader(ws):
    last_rx = time.time()
    msg_count = 0

    while True:
        try:
            raw = await asyncio.wait_for(ws.recv(), timeout=30.0)
            last_rx = time.time()
        except asyncio.TimeoutError:
            # Keepalive ping
            try:
                pong = await ws.ping()
                await asyncio.wait_for(pong, timeout=10.0)
            except Exception as e:
                raise RuntimeError(f"pumpportal keepalive failed: {e}")
            # Reconnect if totally idle
            if (time.time() - last_rx) >= 75:
                raise RuntimeError("pumpportal idle reconnect")
            continue

        try:
            data = json.loads(raw)
        except Exception:
            continue

        mint = normalize_mint(data.get("mint") or data.get("token") or data.get("tokenAddress") or "")
        if not mint or mint == EXCLUDED_TOKEN:
            continue

        tx_type = (data.get("txType") or data.get("type") or "").lower()

        # Discovery
        is_discovery = (
            ("tokenCreated" in data) or
            ("bondingCurve" in data) or
            (data.get("method") == "subscribeNewToken") or
            (tx_type == "create") or
            ("initialBuy" in data and "bondingCurveKey" in data)
        )

        if is_discovery and mint not in SEEN_MINTS:
            SEEN_MINTS.add(mint)
            if mint not in TOKENS_META:
                TOKENS_META[mint] = TokenMeta(mint=mint, created_at=now_iso(), is_create=True)
            log.info("[discover] %s", mint[:8])
            start_stream(mint)
            process_mint(mint, created=True)

        # Trade data
        sol_amt_raw = data.get("solAmount") or data.get("sol_amount") or data.get("sol")
        tok_amt_raw = data.get("tokenAmount") or data.get("token_amount") or data.get("amount")

        try:
            sol_amt = float(sol_amt_raw) if sol_amt_raw is not None else None
            tok_amt = float(tok_amt_raw) if tok_amt_raw is not None else None
        except Exception:
            sol_amt = tok_amt = None

        if sol_amt and tok_amt and sol_amt > 0 and tok_amt > 0:
            sol_usd = float(SOL_USD.get("value") or 0)
            if sol_usd <= 0:
                continue
            try:
                price_usd = (sol_amt / tok_amt) * sol_usd
            except Exception:
                continue

            # Ensure meta exists
            if mint not in TOKENS_META:
                TOKENS_META[mint] = TokenMeta(mint=mint, created_at=now_iso(), is_create=False)

            rt = TOKENS_RT.setdefault(mint, TokenRuntime())
            rt.price_usd = price_usd
            rt.updated_at = now_iso()
            rt.last_source = "pump"
            rt.has_live_trades = True

            if rt.initial_price is None:
                rt.initial_price = price_usd

            trade_side = "buy" if tx_type != "sell" else "sell"
            if trade_side == "buy":
                rt.buy_count += 1
            else:
                rt.sell_count += 1
            total = rt.buy_count + rt.sell_count
            rt.buy_ratio = rt.buy_count / max(total, 1)

            PRICE_HISTORY[mint].append(price_usd)
            TRADE_DEQUE[mint].append((now_iso(), trade_side, float(sol_amt)))

            msg_count += 1
            if msg_count % 100 == 0:
                log.info("[pumpportal] %d trades processed, %d mints tracked", msg_count, len(TOKENS_META))


async def pumpportal_hub():
    backoff = 1.0
    while True:
        try:
            log.info("[pumpportal] connecting to %s", PUMPPORTAL_WS)
            async with websockets.connect(
                PUMPPORTAL_WS,
                ping_interval=None,   # We handle pings manually
                ping_timeout=None,
                open_timeout=15,
                close_timeout=5,
                max_queue=1024,
                max_size=2**23,
            ) as ws:
                log.info("[pumpportal] connected")

                # Subscribe to discovery feeds
                await ws.send(json.dumps({"method": "subscribeNewToken"}))
                await ws.send(json.dumps({"method": "subscribeMigration"}))
                log.info("[pumpportal] discovery subscriptions active")

                # Re-subscribe existing keys on reconnect
                if PUMP_KEYS:
                    keys = list(PUMP_KEYS)
                    for i in range(0, len(keys), 100):
                        await ws.send(json.dumps({"method": "subscribeTokenTrade", "keys": keys[i:i+100]}))
                    log.info("[pumpportal] re-subscribed %d keys", len(PUMP_KEYS))

                reader = asyncio.create_task(_pumpportal_reader(ws))
                manager = asyncio.create_task(_pumpportal_manager(ws))

                done, pending = await asyncio.wait(
                    {reader, manager}, return_when=asyncio.FIRST_COMPLETED
                )
                for t in pending:
                    t.cancel()
                await asyncio.gather(*pending, return_exceptions=True)

            backoff = 1.0

        except Exception as e:
            log.warning("[pumpportal] error: %s — reconnecting in %.1fs", e, backoff)
            await asyncio.sleep(min(30.0, backoff))
            backoff = min(backoff * 1.7, 30.0)