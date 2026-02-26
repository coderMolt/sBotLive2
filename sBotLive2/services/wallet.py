from __future__ import annotations
import asyncio
import httpx
from typing import Dict, Any, Tuple
from core.logger import log
from core.config import RPC_URL, HTTP_TIMEOUT
from core.state import SOL_USD

WALLET_STATE: Dict[str, Any] = {
    "connected": False,
    "mode": "",
    "pubkey": "",
    "private_key": "",
    "sol_balance": 0.0,
    "last_balance_ts": 0.0,
}


def _is_base58(s: str) -> bool:
    import re
    return bool(re.match(r'^[1-9A-HJ-NP-Za-km-z]+$', s))


def generate_wallet() -> Tuple[bool, Dict[str, str]]:
    """Generate a brand new Solana keypair."""
    try:
        from solders.keypair import Keypair
        import base58
    except ImportError:
        return False, {"error": "Install required: pip install solders base58"}

    try:
        kp = Keypair()
        pubkey = str(kp.pubkey())
        secret_bytes = bytes(kp)
        private_b58 = base58.b58encode(secret_bytes).decode("utf-8")
        log.info("[wallet] generated new wallet: %s", pubkey[:8] + "..." + pubkey[-4:])
        return True, {
            "pubkey": pubkey,
            "private_key": private_b58,
        }
    except Exception as e:
        return False, {"error": str(e)}


def connect_wallet_readonly(pubkey: str) -> Tuple[bool, str]:
    pk = pubkey.strip()
    if not pk or len(pk) < 32 or len(pk) > 44 or not _is_base58(pk):
        return False, "invalid_public_key"
    WALLET_STATE["connected"] = True
    WALLET_STATE["mode"] = "readonly"
    WALLET_STATE["pubkey"] = pk
    WALLET_STATE["private_key"] = ""
    log.info("[wallet] readonly: %s", pk[:8] + "..." + pk[-4:])
    return True, pk


def connect_wallet_full(private_key: str) -> Tuple[bool, str]:
    try:
        import base58
        from solders.keypair import Keypair
    except ImportError:
        return False, "Install required: pip install solders base58"

    pk = private_key.strip()
    if not pk:
        return False, "empty_key"

    try:
        key_bytes = base58.b58decode(pk)
        kp = Keypair.from_bytes(key_bytes)
        pubkey = str(kp.pubkey())
        WALLET_STATE["connected"] = True
        WALLET_STATE["mode"] = "full"
        WALLET_STATE["pubkey"] = pubkey
        WALLET_STATE["private_key"] = pk
        log.info("[wallet] full: %s", pubkey[:8] + "..." + pubkey[-4:])
        return True, pubkey
    except Exception as e:
        return False, "Invalid private key: " + str(e)


def disconnect_wallet():
    WALLET_STATE["connected"] = False
    WALLET_STATE["mode"] = ""
    WALLET_STATE["pubkey"] = ""
    WALLET_STATE["private_key"] = ""
    WALLET_STATE["sol_balance"] = 0.0
    log.info("[wallet] disconnected")


def can_trade() -> bool:
    return WALLET_STATE["connected"] and WALLET_STATE["mode"] == "full"


def get_keypair():
    if not can_trade():
        return None
    try:
        import base58
        from solders.keypair import Keypair
        return Keypair.from_bytes(base58.b58decode(WALLET_STATE["private_key"]))
    except Exception:
        return None


def wallet_status() -> Dict[str, Any]:
    sol_usd = float(SOL_USD.get("value") or 0)
    usd_val = WALLET_STATE["sol_balance"] * sol_usd if sol_usd > 0 else 0.0
    return {
        "connected": WALLET_STATE["connected"],
        "mode": WALLET_STATE["mode"],
        "can_trade": can_trade(),
        "pubkey": WALLET_STATE["pubkey"],
        "sol_balance": WALLET_STATE["sol_balance"],
        "usd_balance": usd_val,
        "sol_usd": sol_usd,
    }


async def refresh_sol_balance():
    if not WALLET_STATE["connected"] or not WALLET_STATE["pubkey"]:
        return
    try:
        payload = {
            "jsonrpc": "2.0", "id": 1,
            "method": "getBalance",
            "params": [WALLET_STATE["pubkey"]]
        }
        async with httpx.AsyncClient(timeout=HTTP_TIMEOUT) as http:
            r = await http.post(RPC_URL, json=payload)
            res = r.json()
            lamports = res.get("result", {}).get("value", 0)
            WALLET_STATE["sol_balance"] = float(lamports) / 1e9
            import time
            WALLET_STATE["last_balance_ts"] = time.time()
    except Exception as e:
        log.warning("[wallet] balance error: %s", e)


async def wallet_balance_loop():
    while True:
        try:
            if WALLET_STATE["connected"]:
                await refresh_sol_balance()
        except Exception:
            pass
        await asyncio.sleep(30.0)