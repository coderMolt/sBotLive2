from __future__ import annotations
from typing import Dict, Deque, Tuple
from collections import defaultdict, deque

from core.models import TokenMeta, TokenRuntime, Event

TOKENS_META: Dict[str, TokenMeta] = {}
TOKENS_RT: Dict[str, TokenRuntime] = {}
PRICE_HISTORY: Dict[str, Deque[float]] = defaultdict(lambda: deque(maxlen=2000))
TRADE_DEQUE: Dict[str, Deque[Tuple[str, str, float]]] = defaultdict(lambda: deque(maxlen=500))  # (ts, side, volume)

SEEN_MINTS: set[str] = set()
SEEN_SIGS: set[str] = set()

SOL_USD = {"value": 0.0, "ts": 0.0}

EVENT_LOG: Deque[Event] = deque(maxlen=5000)
SELL_LOG: Deque[dict] = deque(maxlen=500)

SESSION_STATE = {"peak": 0.0, "paused_until": 0.0}

# Tracks the wallet equity at the moment live mode was switched on
# so return% is computed vs real starting balance, not paper $10k
LIVE_STATE: dict = {
    "initial_equity": 0.0,
    "switched_at":    0.0,
}