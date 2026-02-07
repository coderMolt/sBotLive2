from __future__ import annotations
import re
from datetime import datetime, timezone

_B58_CHARS = set("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")
_B58_RE = re.compile(r'^[1-9A-HJ-NP-Za-km-z]{32,44}$')

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()

def iso_to_ts(s: str) -> float:
    if not s:
        return 0.0
    try:
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        return 0.0

def normalize_mint(m: str) -> str:
    """
    Minimal normalization: strip whitespace, validate base58.
    Do NOT aggressively strip characters — PumpPortal already
    sends clean mint addresses.
    """
    if not m:
        return ""
    m2 = m.strip()
    # If it's already a valid base58 mint, return as-is
    if _B58_RE.match(m2):
        return m2
    # Try stripping a "pump" suffix (some older formats)
    if m2.endswith("pump") and len(m2) > 36:
        candidate = m2[:-4]
        if _B58_RE.match(candidate):
            return candidate
    # Last resort: filter to base58 chars only
    b58 = ''.join(ch for ch in m2 if ch in _B58_CHARS)
    if len(b58) >= 32 and _B58_RE.match(b58):
        return b58
    # Return original stripped if nothing works (let caller validate)
    return m2

def is_valid_mint(m: str) -> bool:
    """Check if a mint address looks valid (32-44 base58 chars)."""
    if not m:
        return False
    return bool(_B58_RE.match(m)) and len(m) >= 32