import os

# Sniper gating defaults
OC_ONLY_CREATES = os.getenv("OC_ONLY_CREATES", "1") == "1"
OC_BUY_IMMEDIATE = os.getenv("OC_BUY_IMMEDIATE", "1") == "1"
OC_ENFORCE_TXN = os.getenv("OC_ENFORCE_TXN", "1") == "1"
OC_MIN_TXN = int(os.getenv("OC_MIN_TXN", "5"))

# Buy params
ENFORCE_RISE = os.getenv("ENFORCE_RISE", "0") == "1"
MIN_RISE_PCT = float(os.getenv("MIN_RISE_PCT", "0.0"))
ENFORCE_TARGET_PRICE = os.getenv("ENFORCE_TARGET_PRICE", "0") == "1"
TARGET_ENTRY_PRICE = float(os.getenv("TARGET_ENTRY_PRICE", "0.0"))

# Risk
RISK_PCT = float(os.getenv("RISK_PCT", "0.10"))
MAX_GROSS_EXPOSURE_PCT = float(os.getenv("MAX_GROSS_EXPOSURE_PCT", "0.85"))
MAX_OPEN_POS = int(os.getenv("MAX_OPEN_POS", "6"))

# Session controls
SESSION_PT_PCT = float(os.getenv("SESSION_PT_PCT", "0.0"))
SESSION_SL_PCT = float(os.getenv("SESSION_SL_PCT", "15.0"))

# RPC
RPC_URL = os.getenv("RPC_URL", "https://api.mainnet-beta.solana.com")
WS_URL = os.getenv("WS_URL", "wss://api.mainnet-beta.solana.com")
PUMPPORTAL_WS = os.getenv("PUMPPORTAL_WS", "wss://pumpportal.fun/api/data")
PUMP_PROGRAM_ID = os.getenv("PUMP_PROGRAM_ID", "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P")

# Jupiter
JUP_BASE  = os.getenv("JUP_BASE",  "https://lite.jup.ag/swap/v1")
JUP_QUOTE = f"{JUP_BASE}/quote"
JUP_SWAP  = f"{JUP_BASE}/swap"

# Slippage for live Jupiter swaps (pump/meme tokens need 3000-5000 bps)
SLIPPAGE_BPS    = int(os.getenv("SLIPPAGE_BPS", "5000"))    # 50% default for meme coins
MIN_NOTIONAL_USD = float(os.getenv("MIN_NOTIONAL_USD", "2.0"))  # never trade below $2
# Priority fee per tx — 500_000 lamports = 0.0005 SOL. Raise if txs keep failing on-chain.
PRIORITY_FEE_LAMPORTS = int(os.getenv("PRIORITY_FEE_LAMPORTS", "500000"))

# Price feeds
RAY_PRICE_URL = os.getenv("RAY_PRICE_URL", "https://api-v3.raydium.io/mint/price?mints={mint}")
JUP_PRICE_URL = os.getenv("JUP_PRICE_URL", "https://lite.jup.ag/price/v2?ids={mint}")
COINGECKO_SOL_URL = os.getenv("COINGECKO_SOL_URL", "https://api.coingecko.com/api/v3/simple/price?ids=solana&vs_currencies=usd")
RUGCHECK_URL = os.getenv("RUGCHECK_URL", "https://api.rugcheck.xyz/v1/tokens")
DEXSCREENER_URL = os.getenv("DEXSCREENER_URL", "https://api.dexscreener.com/latest/dex/tokens/{mint}")

# Pre-buy safety
PRE_BUY_MAX_SCORE = float(os.getenv("PRE_BUY_MAX_SCORE", "80"))
PRE_BUY_MIN_LIQ = float(os.getenv("PRE_BUY_MIN_LIQ", "0"))

# Timing
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "12"))
PRICE_POLL_SEC = float(os.getenv("PRICE_POLL_SEC", "8.0"))
SOL_USD_POLL_SEC = float(os.getenv("SOL_USD_POLL_SEC", "20.0"))
CLEANUP_INTERVAL_SEC = float(os.getenv("CLEANUP_INTERVAL_SEC", "300"))
STALE_TOKEN_AGE_SEC = float(os.getenv("STALE_TOKEN_AGE_SEC", "3600"))
POLL_FALLBACK_SEC = float(os.getenv("POLL_FALLBACK_SEC", "8.0"))

# Server
DASHBOARD_HOST = os.getenv("DASHBOARD_HOST", "0.0.0.0")
DASHBOARD_PORT = int(os.getenv("DASHBOARD_PORT", "8090"))

# Wallet (env-based fallback)
PRIVATE_KEY = os.getenv("PRIVATE_KEY", "").strip()