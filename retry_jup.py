#!/usr/bin/env python3
import asyncio
import os
import sys
import time

# Ensure project package is importable when run from workspace root
ROOT = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(ROOT, 'sBotLive2'))

from services.live_exec import _get_quote, _get_swap_tx, JUP_QUOTE, get_keypair


async def attempt_once(i, mint, amount, slippage_bps=5000):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] ATTEMPT {i}: Using Jupiter endpoint: {JUP_QUOTE}")
    try:
        quote = await _get_quote('So11111111111111111111111111111111111111112', mint, amount, slippage_bps=slippage_bps)
    except Exception as e:
        print(f"QUOTE EXCEPTION: {e}")
        return False
    if not quote:
        print("QUOTE FAILED")
        return False
    out = quote.get('outAmount')
    print(f"QUOTE OK, outAmount: {out}")

    # determine valid public key: use wallet keypair if available
    kp = get_keypair()
    pubkey = str(kp.pubkey()) if kp else "4Nd1mLxM8gxkN5REY8vHUCKYy6Q4Y6UEZTW4UR5h4oG1"

    try:
        swap = await _get_swap_tx(quote, pubkey)
    except Exception as e:
        print(f"SWAP EXCEPTION: {e}")
        return False
    if swap:
        print(f"SWAP_TX OK (len={len(swap)})")
        return True
    print("SWAP_TX FAILED")
    return False


async def main():
    # Default to USDC route; adjust as needed
    mint = os.getenv('JUP_TEST_MINT', 'EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v')
    amount = int(os.getenv('JUP_TEST_AMOUNT', '10000000'))
    slippage = int(os.getenv('JUP_TEST_SLIPPAGE', '5000'))

    i = 1
    while True:
        try:
            ok = await attempt_once(i, mint, amount, slippage_bps=slippage)
            if ok:
                print(f"SUCCESS on attempt {i}")
                return
        except Exception as e:
            print(f"UNEXPECTED ERROR: {e}")
        i += 1
        await asyncio.sleep(1)


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print('Interrupted by user')