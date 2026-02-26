from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional, Dict, Any

@dataclass
class TokenMeta:
    mint: str
    name: str = "Unknown"
    symbol: str = ""
    created_at: str = ""
    is_create: bool = False
    risk_ok: bool = True
    total_liquidity: float = 0.0
    score_norm: float = 0.0
    top_10_holder_pct: float = 0.0
    creator_pct: float = 0.0
    has_freeze_auth: bool = False
    has_mint_auth: bool = False
    # ── DexScreener enrichment ──────────────────────────────────────────────
    market_cap: float = 0.0          # FDV / market cap in USD
    volume_5m: float = 0.0           # Trading volume in the last 5 minutes
    volume_1h: float = 0.0           # Trading volume in the last hour
    price_change_5m: float = 0.0     # % price change over last 5 minutes
    price_change_1h: float = 0.0     # % price change over last hour
    buys_5m: int = 0                 # Buy transaction count (5m window)
    sells_5m: int = 0                # Sell transaction count (5m window)
    buys_1h: int = 0                 # Buy transaction count (1h window)
    sells_1h: int = 0                # Sell transaction count (1h window)
    lp_locked_pct: float = 0.0       # % of LP tokens locked (from Rugcheck)
    pair_age_sec: float = 0.0        # Seconds since pair created on DEX
    is_migrated: bool = False        # True if pump.fun token migrated to Raydium
    dex_enriched: bool = False       # True once DexScreener data is populated
    dex_pair_url: str = ""           # DexScreener pair URL for logging/UI

@dataclass
class TokenRuntime:
    price_usd: Optional[float] = None
    initial_price: Optional[float] = None
    updated_at: Optional[str] = None
    buy_count: int = 0
    sell_count: int = 0
    buy_ratio: float = 0.0
    has_live_trades: bool = False
    last_source: Optional[str] = None
    in_position: bool = False
    entry_price: Optional[float] = None
    position_units: float = 0.0
    pos_open_ts: Optional[str] = None
    trailing_high: float = 0.0
    partial_sold: bool = False

@dataclass
class Event:
    type: str
    mint: str
    source: str
    ts: str
    payload: Dict[str, Any]
