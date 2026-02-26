from __future__ import annotations
from typing import List, Optional, Tuple
import numpy as np
import pandas as pd

def _to_float_array(series) -> np.ndarray:
    """Safely convert a list to a float64 numpy array, dropping non-numeric values."""
    out = []
    for v in series:
        try:
            f = float(v)
            if f == f:  # NaN check
                out.append(f)
        except (TypeError, ValueError):
            pass
    return np.array(out, dtype=np.float64)

def rsi(series: List[float], period=14) -> Optional[float]:
    """Wilder's RSI using EWM smoothing (correct implementation)."""
    if len(series) < period + 1:
        return None
    # Use up to 3x period of history so EWM has time to settle
    s = pd.Series(_to_float_array(series[-(period * 3):]))
    if len(s) < period + 1:
        return None
    delta = s.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(com=period - 1, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(com=period - 1, min_periods=period, adjust=False).mean()
    last_loss = avg_loss.iloc[-1]
    if last_loss == 0:
        return 100.0
    rs = avg_gain.iloc[-1] / last_loss
    return float(100.0 - (100.0 / (1.0 + rs)))

def macd_hist(series: List[float], slow=26, fast=12, signal=9) -> Optional[float]:
    if len(series) < slow:
        return None
    s = pd.Series(_to_float_array(series))
    if len(s) < slow:
        return None
    e1 = s.ewm(span=fast, adjust=False).mean()
    e2 = s.ewm(span=slow, adjust=False).mean()
    macd = e1 - e2
    sig = macd.ewm(span=signal, adjust=False).mean()
    return float(macd.iloc[-1] - sig.iloc[-1])

def bollinger(series: List[float], window=20, nstd=2) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    if len(series) < window:
        return None, None, None
    arr = _to_float_array(series[-window:])
    if len(arr) < window:
        return None, None, None
    sma = arr.mean()
    std = arr.std()
    return float(sma - nstd * std), float(sma), float(sma + nstd * std)

def vwap(prices: List[float], volumes: List[float]) -> Optional[float]:
    if not prices or not volumes or len(prices) != len(volumes):
        return None
    p = _to_float_array(prices)
    v = _to_float_array(volumes)
    if len(p) == 0 or len(p) != len(v):
        return None
    vol_sum = np.sum(v)
    if vol_sum <= 0:
        return None
    return float(np.sum(p * v) / vol_sum)

def rate_of_change(series: List[float], period: int = 12) -> Optional[float]:
    if len(series) < period + 1:
        return None
    try:
        current = float(series[-1])
        past = float(series[-(period + 1)])
    except (TypeError, ValueError):
        return None
    if past <= 0:
        return None
    return float((current - past) / past * 100.0)

def obv_trend(trade_vols: List[float], trade_sides: List[str]) -> Optional[float]:
    if len(trade_vols) < 10:
        return None
    obv = 0.0
    for v, side in zip(trade_vols, trade_sides):
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if side == "buy":
            obv += fv
        elif side == "sell":
            obv -= fv
    total = sum(abs(float(v)) for v in trade_vols if isinstance(v, (int, float)))
    if total <= 0:
        return None
    return float(obv / total)