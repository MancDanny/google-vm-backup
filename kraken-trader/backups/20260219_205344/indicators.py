"""
KrakenAI Trader — Technical Indicators
Calculates RSI, Bollinger Bands, EMAs, and Volume MA from candle data
"""

import numpy as np
from typing import List, Dict, Optional, Tuple
from config import INDICATORS


def calculate_rsi(closes: List[float], period: int = None) -> Optional[float]:
    """Calculate RSI (Relative Strength Index)"""
    if period is None:
        period = INDICATORS.rsi_period
    if len(closes) < period + 1:
        return None

    deltas = np.diff(closes)
    gains = np.where(deltas > 0, deltas, 0)
    losses = np.where(deltas < 0, -deltas, 0)

    # Wilder's smoothing (exponential)
    avg_gain = np.mean(gains[:period])
    avg_loss = np.mean(losses[:period])

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period

    if avg_loss == 0:
        return 100.0

    rs = avg_gain / avg_loss
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return round(rsi, 2)


def calculate_bollinger_bands(closes: List[float], period: int = None,
                               std_mult: float = None) -> Optional[Tuple[float, float, float]]:
    """Calculate Bollinger Bands. Returns (upper, middle, lower)"""
    if period is None:
        period = INDICATORS.bb_period
    if std_mult is None:
        std_mult = INDICATORS.bb_std
    if len(closes) < period:
        return None

    recent = closes[-period:]
    middle = np.mean(recent)
    std = np.std(recent)
    upper = middle + (std_mult * std)
    lower = middle - (std_mult * std)

    return (round(upper, 4), round(middle, 4), round(lower, 4))


def calculate_ema(closes: List[float], period: int) -> Optional[float]:
    """Calculate Exponential Moving Average"""
    if len(closes) < period:
        return None

    multiplier = 2 / (period + 1)
    ema = np.mean(closes[:period])  # SMA for initial value

    for price in closes[period:]:
        ema = (price - ema) * multiplier + ema

    return round(ema, 4)


def calculate_volume_ma(volumes: List[float], period: int = None) -> Optional[float]:
    """Calculate Volume Moving Average"""
    if period is None:
        period = INDICATORS.volume_ma_period
    if len(volumes) < period:
        return None

    return round(np.mean(volumes[-period:]), 2)


def calculate_all_indicators(candles: List[Dict]) -> Dict:
    """
    Calculate all indicators from candle data.
    candles: list of dicts with keys: timestamp, open, high, low, close, volume
    Returns dict with all indicator values
    """
    if not candles or len(candles) < INDICATORS.bb_period:
        return {}

    closes = [c["close"] for c in candles]
    volumes = [c["volume"] for c in candles]

    rsi = calculate_rsi(closes)
    bb = calculate_bollinger_bands(closes)
    ema_fast = calculate_ema(closes, INDICATORS.ema_fast)
    ema_slow = calculate_ema(closes, INDICATORS.ema_slow)
    vol_ma = calculate_volume_ma(volumes)

    result = {
        "rsi": rsi,
        "ema_fast": ema_fast,
        "ema_slow": ema_slow,
        "volume_ma": vol_ma,
        "current_price": closes[-1],
        "current_volume": volumes[-1],
    }

    if bb:
        result["bb_upper"] = bb[0]
        result["bb_middle"] = bb[1]
        result["bb_lower"] = bb[2]

    return result


def get_rsi_history(closes: List[float], period: int = None, lookback: int = 10) -> List[float]:
    """Get RSI values for the last N candles"""
    if period is None:
        period = INDICATORS.rsi_period

    rsi_values = []
    for i in range(lookback):
        end_idx = len(closes) - i
        if end_idx < period + 1:
            break
        rsi = calculate_rsi(closes[:end_idx], period)
        if rsi is not None:
            rsi_values.append(rsi)

    return list(reversed(rsi_values))


def detect_divergence(closes: List[float], rsi_values: List[float],
                      lookback: int = 5) -> Optional[str]:
    """
    Detect RSI divergence.
    Returns 'bullish_divergence', 'bearish_divergence', or None
    """
    if len(closes) < lookback or len(rsi_values) < lookback:
        return None

    recent_closes = closes[-lookback:]
    recent_rsi = rsi_values[-lookback:]

    # Bearish divergence: price making higher highs, RSI making lower highs
    if recent_closes[-1] > recent_closes[0] and recent_rsi[-1] < recent_rsi[0]:
        return "bearish_divergence"

    # Bullish divergence: price making lower lows, RSI making higher lows
    if recent_closes[-1] < recent_closes[0] and recent_rsi[-1] > recent_rsi[0]:
        return "bullish_divergence"

    return None


def analyze_trend(candles: List[Dict], lookback: int = 10) -> Dict:
    """
    Analyze the trend direction and strength.
    Returns trend info dict.
    """
    if len(candles) < lookback:
        return {"direction": "unknown", "strength": 0}

    recent = candles[-lookback:]
    closes = [c["close"] for c in recent]
    highs = [c["high"] for c in recent]
    lows = [c["low"] for c in recent]

    # Check for lower highs and lower lows (downtrend)
    lower_highs = sum(1 for i in range(1, len(highs)) if highs[i] < highs[i-1])
    lower_lows = sum(1 for i in range(1, len(lows)) if lows[i] < lows[i-1])
    higher_highs = sum(1 for i in range(1, len(highs)) if highs[i] > highs[i-1])
    higher_lows = sum(1 for i in range(1, len(lows)) if lows[i] > lows[i-1])

    total = lookback - 1

    if lower_highs / total > 0.6 and lower_lows / total > 0.5:
        direction = "downtrend"
        strength = (lower_highs + lower_lows) / (2 * total)
    elif higher_highs / total > 0.6 and higher_lows / total > 0.5:
        direction = "uptrend"
        strength = (higher_highs + higher_lows) / (2 * total)
    else:
        direction = "ranging"
        strength = 0.3

    # Price change over lookback
    price_change_pct = ((closes[-1] - closes[0]) / closes[0]) * 100

    return {
        "direction": direction,
        "strength": round(strength, 2),
        "price_change_pct": round(price_change_pct, 2),
        "lower_highs": lower_highs,
        "higher_lows": higher_lows,
    }


def price_relative_to_levels(price: float, indicators: Dict) -> Dict:
    """
    Calculate where price sits relative to key levels.
    Useful for Tier 1 trigger logic.
    """
    levels = {}

    if "bb_upper" in indicators and indicators["bb_upper"]:
        levels["pct_from_bb_upper"] = round(
            ((price - indicators["bb_upper"]) / indicators["bb_upper"]) * 100, 3)
        levels["pct_from_bb_middle"] = round(
            ((price - indicators["bb_middle"]) / indicators["bb_middle"]) * 100, 3)
        levels["pct_from_bb_lower"] = round(
            ((price - indicators["bb_lower"]) / indicators["bb_lower"]) * 100, 3)

    if indicators.get("ema_fast"):
        levels["pct_from_ema_fast"] = round(
            ((price - indicators["ema_fast"]) / indicators["ema_fast"]) * 100, 3)

    if indicators.get("ema_slow"):
        levels["pct_from_ema_slow"] = round(
            ((price - indicators["ema_slow"]) / indicators["ema_slow"]) * 100, 3)

    # Determine zone
    if "bb_upper" in indicators:
        bb_range = indicators["bb_upper"] - indicators["bb_lower"]
        if bb_range > 0:
            position_in_bb = (price - indicators["bb_lower"]) / bb_range
            levels["bb_position"] = round(position_in_bb, 3)  # 0 = at lower BB, 1 = at upper BB

    return levels
