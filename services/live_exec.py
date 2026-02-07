from __future__ import annotations
import base64
import time
import httpx
from typing import Tuple, Optional

from core.state import SOL_USD, TOKENS_RT
from core.config import RPC_URL, HTTP_TIMEOUT
from core.logger import log
from services.wallet import get_keypair, WALLET_STATE

# Jupiter V6
JUP_QUOTE = "https://quote-api.jup.ag/v6/quote"
JUP_SWAP  = "https://quote-api.jup.ag/v6/swap"

SOL_MINT = "So11111111111111111111111111111111111111112"
LAMPORTS = 1_000_000_000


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
        r = await http.get(url)
        if r.status_code != 200:
            log.warning("[live] quote error %d: %s", r.status_code, r.text[:200])
            return None
        data = r.json()
        if "error" in data:
            log.warning("[live] quote error: %s", data["error"])
            return None
        return data


async def _get_swap_tx(quote: dict, user_pubkey: str) -> Optional[str]:
    """Get the serialized swap transaction from Jupiter."""
    payload = {
        "quoteResponse": quote,
        "userPublicKey": user_pubkey,
        "wrapAndUnwrapSol": True,
        "dynamicComputeUnitLimit": True,
        "prioritizationFeeLamports": {
            "priorityLevelWithMaxLamports": {
                "maxLamports": 5_000_000,
                "priorityLevel": "high",
            }
        },
    }
    async with httpx.AsyncClient(timeout=15.0) as http:
        r = await http.post(JUP_SWAP, json=payload)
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
                    "skipPreflight": True,
                    "maxRetries": 3,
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
                        log.warning("[live] sendTransaction logs: %s", err_data["logs"][-3:])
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
                "params": [[sig], {"searchTransactionHistory": False}],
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
    slippage_bps: int = 1500,
) -> Tuple[bool, Optional[float], str]:
    """
    Buy a token with SOL via Jupiter.
    Returns (success, entry_price_usd, tx_signature_or_error)
    """
    kp = get_keypair()
    if not kp:
        return False, None, "wallet_not_connected"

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
    ok, sig = await _sign_and_send(swap_b64)
    if not ok:
        return False, None, sig

    log.info("[live] BUY sent: %s", sig[:20])

    # Step 4: Confirm
    confirmed = await _confirm_tx(sig, timeout_sec=30.0)
    if not confirmed:
        log.warning("[live] BUY tx not confirmed within timeout: %s", sig[:20])
        # Still return the sig — it may confirm later
        return True, None, sig

    # Calculate entry price
    # outAmount is in token base units — assume 6 decimals for pump tokens
    decimals = 6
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
    slippage_bps: int = 500,
) -> Tuple[bool, str]:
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
    if token_balance is None or token_balance <= 0:
        return False, "no_token_balance_found"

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
    confirmed = await _confirm_tx(sig, timeout_sec=30.0)
    if not confirmed:
        log.warning("[live] SELL tx not confirmed: %s", sig[:20])

    sol_out = int(quote.get("outAmount", 0)) / LAMPORTS
    log.info("[live] SELL %s %s | got %.4f SOL | sig=%s",
             "CONFIRMED" if confirmed else "PENDING", mint[:8], sol_out, sig[:16])

    from services.wallet import refresh_sol_balance
    import asyncio
    asyncio.create_task(refresh_sol_balance())

    return True, sig


async def _get_token_balance(owner: str, mint: str) -> Optional[int]:
    """Get token balance in raw atoms for a specific mint."""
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
            accounts = res.get("result", {}).get("value", [])
            if not accounts:
                return None
            total = 0
            for acc in accounts:
                info = acc.get("account", {}).get("data", {}).get("parsed", {}).get("info", {})
                amt = info.get("tokenAmount", {})
                total += int(amt.get("amount", 0))
            return total
    except Exception as e:
        log.warning("[live] token balance error: %s", e)
        return None