from __future__ import annotations
import base64
import time
import socket
import os as _os
import httpx
from typing import Tuple, Optional

from core.state import SOL_USD, TOKENS_RT
from core.config import RPC_URL, HTTP_TIMEOUT
from core.logger import log
from services.wallet import get_keypair, WALLET_STATE

SOL_MINT = "So11111111111111111111111111111111111111112"
LAMPORTS = 1_000_000_000

# ── Jupiter endpoint auto-detection ──────────────────────────────────────────
_env_base    = _os.getenv("JUP_BASE", "")
_JUP_API_KEY = _os.getenv("JUP_API_KEY", "")  # free key from portal.jup.ag

# Each entry: (quote_url, swap_url, needs_key)
# Paths differ per host — do not assume they share the same path structure.
_JUP_CANDIDATES = [
    # host                             quote path              swap path          needs_key
    ("https://lite.jup.ag",           "/swap/v1/quote",       "/swap/v1/swap",   False),
    ("https://public.jupiterapi.com", "/quote",               "/swap",           False),
    ("https://api.jup.ag",            "/swap/v1/quote",       "/swap/v1/swap",   True),
]

def _jup_headers(needs_key: bool = False) -> dict:
    # Always send the key if we have one — harmless on free endpoints, required on api.jup.ag
    if _JUP_API_KEY:
        return {"Authorization": f"Bearer {_JUP_API_KEY}"}
    return {}

def _resolve(host: str) -> bool:
    h = host.replace("https://", "").replace("http://", "").split("/")[0]
    try:
        socket.getaddrinfo(h, 443, socket.AF_INET)
        return True
    except Exception:
        return False

async def _probe_jup_candidate(host: str, quote_path: str, needs_key: bool) -> bool:
    """HTTP-test a candidate with a real quote request. Returns True on HTTP 200."""
    USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
    url = (host + quote_path
           + "?inputMint=" + SOL_MINT
           + "&outputMint=" + USDC + "&amount=100000&slippageBps=50")
    try:
        async with httpx.AsyncClient(timeout=8.0) as http:
            r = await http.get(url, headers=_jup_headers(needs_key))
            if r.status_code == 200:
                return True
            log.debug("[live] probe %s%s -> %d", host, quote_path, r.status_code)
            return False
    except Exception as e:
        log.debug("[live] probe %s -> %s", host, e)
        return False

async def _pick_jup_async() -> tuple:
    """Returns (host, quote_path, swap_path) for the first working candidate."""
    if _env_base:
        log.info("[live] Jupiter base from .env: %s", _env_base)
        return (_env_base, "/quote", "/swap")
    for host, qpath, spath, needs_key in _JUP_CANDIDATES:
        if not _resolve(host):
            log.debug("[live] Jupiter DNS fail: %s", host)
            continue
        if await _probe_jup_candidate(host, qpath, needs_key):
            log.info("[live] Jupiter endpoint OK: %s%s", host, qpath)
            return (host, qpath, spath)
        if needs_key and not _JUP_API_KEY:
            log.debug("[live] %s needs API key (set JUP_API_KEY in .env)", host)
        else:
            log.debug("[live] Jupiter probe rejected: %s%s", host, qpath)
    if _resolve("https://api.jup.ag") and not _JUP_API_KEY:
        log.warning(
            "[live] *** api.jup.ag resolves but returned 401. "
            "Get a FREE key at https://portal.jup.ag and add JUP_API_KEY=<key> to .env ***"
        )
    log.warning("[live] All Jupiter probes failed, falling back to first candidate")
    h, qp, sp, _ = _JUP_CANDIDATES[0]
    return (h, qp, sp)

def _pick_jup_sync() -> tuple:
    if _env_base:
        return (_env_base, "/quote", "/swap")
    for host, qpath, spath, _ in _JUP_CANDIDATES:
        if _resolve(host):
            return (host, qpath, spath)
    h, qp, sp, _ = _JUP_CANDIDATES[0]
    return (h, qp, sp)

_jup_host, _jup_qpath, _jup_spath = _pick_jup_sync()
_JUP_BASE = _jup_host
JUP_QUOTE = _jup_host + _jup_qpath
JUP_SWAP  = _jup_host + _jup_spath

async def init_jupiter():
    """HTTP-probe at startup, lock in the first endpoint that returns 200."""
    global _JUP_BASE, JUP_QUOTE, JUP_SWAP
    host, qpath, spath = await _pick_jup_async()
    _JUP_BASE = host
    JUP_QUOTE = host + qpath
    JUP_SWAP  = host + spath
    log.info("[live] Jupiter locked -> quote=%s  swap=%s", JUP_QUOTE, JUP_SWAP)


async def _get_quote(
    input_mint: str,
    output_mint: str,
    amount: int,
    slippage_bps: int = 1500,
) -> Optional[dict]:
    """Fetch a Jupiter quote."""
    url = (
        JUP_QUOTE
        + "?inputMint=" + input_mint
        + "&outputMint=" + output_mint
        + "&amount=" + str(amount)
        + "&slippageBps=" + str(slippage_bps)
    )
    async with httpx.AsyncClient(timeout=15.0) as http:
        r = await http.get(url, headers=_jup_headers())
        if r.status_code != 200:
            log.warning("[live] quote error %d: %s", r.status_code, r.text[:200])
            return None
        data = r.json()
        if "error" in data:
            log.warning("[live] quote error: %s", data["error"])
            return None
        return data


def _priority_fee_lamports() -> int:
    from core.config import PRIORITY_FEE_LAMPORTS
    return PRIORITY_FEE_LAMPORTS

async def _get_swap_tx(quote: dict, user_pubkey: str) -> Optional[str]:
    """Get the serialized swap transaction from Jupiter."""
    payload = {
        "quoteResponse": quote,
        "userPublicKey": user_pubkey,
        "wrapAndUnwrapSol": True,
        "dynamicComputeUnitLimit": True,
        # Use both forms: integer for v6/community endpoints, object for api.jup.ag
        # Jupiter uses whichever it understands; integer = 500_000 lamports (~0.0005 SOL)
        "prioritizationFeeLamports": _priority_fee_lamports(),
        "priorityLevelWithMaxLamports": {
            "maxLamports": 5_000_000,
            "priorityLevel": "high",
        },
    }
    async with httpx.AsyncClient(timeout=15.0) as http:
        r = await http.post(JUP_SWAP, json=payload, headers=_jup_headers())
        if r.status_code != 200:
            log.warning("[live] swap error %d: %s", r.status_code, r.text[:200])
            return None
        data = r.json()
        return data.get("swapTransaction")


async def _sign_and_send(swap_b64: str) -> Tuple[bool, str]:
    """Sign a Jupiter swap transaction and send it to the RPC."""
    kp = get_keypair()
    if not kp:
        return False, "no_keypair"

    try:
        from solders.transaction import VersionedTransaction
        from solders.keypair import Keypair as SoldersKeypair

        raw_tx = base64.b64decode(swap_b64)
        tx = VersionedTransaction.from_bytes(raw_tx)

        # Sign the transaction
        signed_tx = VersionedTransaction(tx.message, [kp])
        encoded = base64.b64encode(bytes(signed_tx)).decode("utf-8")

        # Send
        rpc_payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "sendTransaction",
            "params": [
                encoded,
                {
                    "skipPreflight": False,  # catch errors BEFORE burning fees
                    "maxRetries": 5,
                    "preflightCommitment": "confirmed",
                    "encoding": "base64",
                },
            ],
        }
        async with httpx.AsyncClient(timeout=15.0) as http:
            r = await http.post(RPC_URL, json=rpc_payload)
            res = r.json()
            if "error" in res:
                raw_err = res["error"]
                # Extract readable message from Solana RPC error
                if isinstance(raw_err, dict):
                    err_msg = raw_err.get("message", str(raw_err))
                    err_code = raw_err.get("code", "")
                    err_data = raw_err.get("data", {})
                    # Include simulation logs if available
                    if isinstance(err_data, dict) and err_data.get("logs"):
                        log.warning("[live] sendTransaction logs: %s", err_data["logs"][-5:])
                    detail = "Solana RPC error"
                    if err_code:
                        detail += " (%s)" % err_code
                    detail += ": %s" % err_msg
                else:
                    err_msg = str(raw_err)
                    detail = "Solana RPC error: %s" % err_msg
                log.warning("[live] sendTransaction error: %s", err_msg)
                return False, detail
            tx_sig = res.get("result")
            if not tx_sig:
                return False, "no_signature_returned"
            return True, str(tx_sig)

    except ImportError:
        return False, "Install required: pip install solders"
    except Exception as e:
        log.warning("[live] sign/send error: %s", e)
        return False, str(e)


async def _confirm_tx(sig: str, timeout_sec: float = 30.0) -> bool:
    """Poll RPC to confirm a transaction."""
    start = time.time()
    while (time.time() - start) < timeout_sec:
        try:
            payload = {
                "jsonrpc": "2.0", "id": 1,
                "method": "getSignatureStatuses",
                "params": [[sig], {"searchTransactionHistory": True}],
            }
            async with httpx.AsyncClient(timeout=10.0) as http:
                r = await http.post(RPC_URL, json=payload)
                res = r.json()
                statuses = res.get("result", {}).get("value", [])
                if statuses and statuses[0]:
                    status = statuses[0]
                    if status.get("err"):
                        log.warning("[live] tx failed: %s", status["err"])
                        return False
                    conf = status.get("confirmationStatus")
                    if conf in ("confirmed", "finalized"):
                        return True
        except Exception:
            pass
        import asyncio
        await asyncio.sleep(2.0)
    return False


async def live_buy_jupiter(
    mint: str,
    usd_amount: float,
    slippage_bps: int = None,   # None = use SLIPPAGE_BPS from config
) -> Tuple[bool, Optional[float], str]:
    """
    Buy a token with SOL via Jupiter.
    Returns (success, entry_price_usd, tx_signature_or_error)
    """
    from core.config import SLIPPAGE_BPS, MIN_NOTIONAL_USD
    if slippage_bps is None:
        slippage_bps = SLIPPAGE_BPS

    kp = get_keypair()
    if not kp:
        return False, None, "wallet_not_connected"

    # Enforce minimum trade size — Jupiter rejects tiny swaps and they waste fees
    if usd_amount < MIN_NOTIONAL_USD:
        log.warning("[live] BUY skipped: $%.2f below MIN_NOTIONAL_USD=$%.2f", usd_amount, MIN_NOTIONAL_USD)
        return False, None, f"below_min_notional(${usd_amount:.2f}<${MIN_NOTIONAL_USD:.2f})"

    # Calculate SOL amount from USD
    sol_price = float(SOL_USD.get("value") or 0)
    if sol_price <= 0:
        return False, None, "sol_price_unavailable"

    sol_amount = usd_amount / sol_price
    lamports = int(sol_amount * LAMPORTS)
    if lamports <= 0:
        return False, None, "amount_too_small"

    # Check balance — explicit zero-balance check first
    balance = WALLET_STATE["sol_balance"]
    needed = sol_amount + 0.01  # include fee buffer
    if balance <= 0:
        return False, None, "wallet_balance_zero: Your wallet has 0 SOL. Please fund your wallet before trading."
    if balance < needed:
        return False, None, "insufficient_balance: Have %.4f SOL, need %.4f SOL (includes fee buffer)." % (
            balance, needed
        )

    pubkey = str(kp.pubkey())
    log.info(
        "[live] BUY %s | $%.2f = %.4f SOL (%d lamports)",
        mint[:8], usd_amount, sol_amount, lamports,
    )

    # Try the full quote -> swap -> sign/send flow, retrying once on transient
    # "Blockhash not found" errors which can occur if the blockhash expires
    # between swap creation and sending.
    attempts = 2
    last_err = None
    for attempt in range(attempts):
        # Step 1: Get quote
        quote = await _get_quote(SOL_MINT, mint, lamports, slippage_bps)
        if not quote:
            return False, None, "no_route_found"

        out_amount_raw = int(quote.get("outAmount", 0))
        log.info("[live] quote: %d lamports -> %d tokens", lamports, out_amount_raw)

        # Step 2: Get swap transaction
        swap_b64 = await _get_swap_tx(quote, pubkey)
        if not swap_b64:
            return False, None, "swap_tx_creation_failed"

        # Step 3: Sign and send
        ok, res = await _sign_and_send(swap_b64)
        if ok:
            # Success
            return True, None, res

        # If transient blockhash error, retry the flow once
        last_err = res
        if isinstance(res, str) and "Blockhash not found" in res:
            log.warning("[live] transient blockhash error, retrying (%d/%d)", attempt + 1, attempts)
            await asyncio.sleep(0.5)
            continue
        # Non-retryable error
        return False, None, res

    # If we exhausted retries
    return False, None, last_err or "swap_failed"
    # Step 4: Confirm — tx must land on-chain before position is recorded
    confirmed = await _confirm_tx(sig, timeout_sec=45.0)
    if not confirmed:
        log.warning("[live] BUY tx FAILED/timed out: %s -- position NOT recorded", sig[:20])
        return False, None, "tx_unconfirmed:" + sig[:20]
        return True, None, sig

    # Calculate entry price using decimals from Jupiter quote (don't hardcode)
    decimals = int(quote.get("outputDecimals") or quote.get("outDecimals") or 6)
    token_amount = out_amount_raw / (10 ** decimals)
    entry_price = usd_amount / max(token_amount, 1e-12) if token_amount > 0 else 0.0

    log.info(
        "[live] BUY CONFIRMED %s | entry=$%.10f | tokens=%.2f | sig=%s",
        mint[:8], entry_price, token_amount, sig[:16],
    )

    # Refresh balance
    from services.wallet import refresh_sol_balance
    import asyncio
    asyncio.create_task(refresh_sol_balance())

    return True, entry_price, sig


async def live_sell_jupiter(
    mint: str,
    fraction: float = 1.0,
    token_amount_override: float = 0,
    slippage_bps: int = None,   # None = use SLIPPAGE_BPS from config
) -> Tuple[bool, str]:
    from core.config import SLIPPAGE_BPS
    if slippage_bps is None:
        slippage_bps = SLIPPAGE_BPS
    """
    Sell a token for SOL via Jupiter.
    Returns (success, tx_signature_or_error)
    """
    kp = get_keypair()
    if not kp:
        return False, "wallet_not_connected"

    # Need SOL for transaction fees
    if WALLET_STATE["sol_balance"] <= 0:
        return False, "wallet_balance_zero: Your wallet has 0 SOL. You need SOL to pay transaction fees."

    pubkey = str(kp.pubkey())

    # Get actual token balance from RPC
    token_balance = await _get_token_balance(pubkey, mint)

    # Fallback: use broker position units converted to atoms
    # This handles RPC rate-limit / account-not-found cases
    if token_balance is None or token_balance <= 0:
        from services.broker import BROKER
        broker_units = BROKER.pos_units.get(mint, 0.0)
        if broker_units > 0:
            # pump.fun tokens always use 6 decimals
            token_balance = int(broker_units * 1_000_000)
            log.warning(
                "[live] SELL %s: RPC balance unavailable — using broker units %.2f → %d atoms",
                mint[:8], broker_units, token_balance,
            )
        else:
            log.warning("[live] SELL %s: no RPC balance and no broker position — cannot sell", mint[:8])
            return False, "no_token_balance_found: Token not found in wallet or broker. May already be sold."

    if token_balance <= 0:
        return False, "sell_amount_zero"

    sell_amount = int(token_balance * max(0.01, min(fraction, 1.0)))
    if sell_amount <= 0:
        return False, "sell_amount_zero"

    log.info(
        "[live] SELL %s | %d atoms (%.1f%%) of %d total",
        mint[:8], sell_amount, fraction * 100, token_balance,
    )

    # Step 1: Quote
    quote = await _get_quote(mint, SOL_MINT, sell_amount, slippage_bps)
    if not quote:
        return False, "no_sell_route"

    # Step 2: Swap TX
    swap_b64 = await _get_swap_tx(quote, pubkey)
    if not swap_b64:
        return False, "swap_tx_creation_failed"

    # Step 3: Sign and send
    ok, sig = await _sign_and_send(swap_b64)
    if not ok:
        return False, sig

    log.info("[live] SELL sent: %s", sig[:20])

    # Step 4: Confirm
    confirmed = await _confirm_tx(sig, timeout_sec=45.0)
    if not confirmed:
        log.warning("[live] SELL tx FAILED/timed out: %s", sig[:20])
        return False, "tx_unconfirmed:" + sig[:20]

    sol_out = int(quote.get("outAmount", 0)) / LAMPORTS
    log.info("[live] SELL %s %s | got %.4f SOL | sig=%s",
             "CONFIRMED" if confirmed else "PENDING", mint[:8], sol_out, sig[:16])

    from services.wallet import refresh_sol_balance
    import asyncio
    asyncio.create_task(refresh_sol_balance())

    return True, sig


async def _get_token_balance(owner: str, mint: str, retries: int = 3) -> Optional[int]:
    """Get token balance in raw atoms for a specific mint. Retries on empty result."""
    for attempt in range(retries):
        try:
            payload = {
                "jsonrpc": "2.0", "id": 1,
                "method": "getTokenAccountsByOwner",
                "params": [
                    owner,
                    {"mint": mint},
                    {"encoding": "jsonParsed"},
                ],
            }
            async with httpx.AsyncClient(timeout=10.0) as http:
                r = await http.post(RPC_URL, json=payload)
                res = r.json()
                if "error" in res:
                    log.warning("[live] getTokenAccountsByOwner RPC error: %s", res["error"])
                accounts = res.get("result", {}).get("value", [])
                if not accounts:
                    if attempt < retries - 1:
                        log.debug("[live] token balance empty on attempt %d, retrying...", attempt + 1)
                        import asyncio as _aio
                        await _aio.sleep(1.5)
                        continue
                    return None
                total = 0
                for acc in accounts:
                    info = acc.get("account", {}).get("data", {}).get("parsed", {}).get("info", {})
                    amt = info.get("tokenAmount", {})
                    total += int(amt.get("amount", 0))
                return total if total > 0 else None
        except Exception as e:
            log.warning("[live] token balance error (attempt %d): %s", attempt + 1, e)
            if attempt < retries - 1:
                import asyncio as _aio
                await _aio.sleep(1.5)
    return None
