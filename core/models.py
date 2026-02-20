from __future__ import annotations
from dataclasses import dataclass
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