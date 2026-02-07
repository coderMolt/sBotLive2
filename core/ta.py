from __future__ import annotations
from typing import List, Optional, Tuple
import numpy as np
import pandas as pd

def rsi(series: List[float], period=14) -> Optional[float]:
    if len(series) < period + 1:
        return None
    arr = np.diff(series[-(period + 1):])
    up = arr.clip(min=0).mean()
    down = (-arr.clip(max=0)).mean()
    if down == 0:
        return 100.0
    rs = up / down
    return 100.0 - (100.0 / (1.0 + rs))

def macd_hist(series: List[float], slow=26, fast=12, signal=9) -> Optional[float]:
    if len(series) < slow:
        return None
    s = pd.Series(series)
    e1 = s.ewm(span=fast, adjust=False).mean()
    e2 = s.ewm(span=slow, adjust=False).mean()
    macd = e1 - e2
    sig = macd.ewm(span=signal, adjust=False).mean()
    return float(macd.iloc[-1] - sig.iloc[-1])

def bollinger(series: List[float], window=20, nstd=2) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    if len(series) < window:
        return None, None, None
    arr = np.array(series[-window:])
    sma = arr.mean()
    std = arr.std()
    return float(sma - nstd * std), float(sma), float(sma + nstd * std)

def vwap(prices: List[float], volumes: List[float]) -> Optional[float]:
    if not prices or not volumes or len(prices) != len(volumes):
        return None
    vol_sum = np.sum(volumes)
    if vol_sum <= 0:
        return None
    return float(np.sum(np.array(prices) * np.array(volumes)) / vol_sum)

def rate_of_change(series: List[float], period: int = 12) -> Optional[float]:
    if len(series) < period + 1:
        return None
    current = float(series[-1])
    past = float(series[-(period + 1)])
    if past <= 0:
        return None
    return float((current - past) / past * 100.0)

def obv_trend(trade_vols: List[float], trade_sides: List[str]) -> Optional[float]:
    if len(trade_vols) < 10:
        return None
    obv = 0.0
    for v, side in zip(trade_vols, trade_sides):
        if side == "buy":
            obv += v
        elif side == "sell":
            obv -= v
    total = sum(abs(v) for v in trade_vols)
    if total <= 0:
        return None
    return float(obv / total)