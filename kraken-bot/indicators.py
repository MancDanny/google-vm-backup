# indicators.py - Technical indicators with CORRECT implementations
"""
Corrected indicator implementations:

1. RSI: Uses Wilder smoothing (exponential), not SMA
2. ADX: Returns smoothed ADX, not just single-period DX
3. ATR: Uses Wilder smoothing for consistency

These match standard implementations in TradingView, etc.
"""

from typing import Optional, List, Tuple


def calculate_sma(data: list, period: int) -> Optional[float]:
    """Simple Moving Average"""
    if len(data) < period:
        return None
    return sum(data[-period:]) / period


def calculate_ema(data: list, period: int) -> Optional[float]:
    """
    Exponential Moving Average.
    
    Uses standard EMA formula: EMA = Price * k + EMA(prev) * (1-k)
    where k = 2 / (period + 1)
    """
    if len(data) < period:
        return None
    
    multiplier = 2 / (period + 1)
    ema = sum(data[:period]) / period  # SMA for first value
    
    for price in data[period:]:
        ema = (price - ema) * multiplier + ema
    
    return ema


def calculate_bollinger_bands(
    closes: list, 
    period: int = 20, 
    std_dev: float = 2.0
) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """
    Calculate Bollinger Bands.
    
    Returns:
        (upper_band, middle_band, lower_band)
    """
    if len(closes) < period:
        return None, None, None
    
    sma = calculate_sma(closes, period)
    if sma is None:
        return None, None, None
    
    # Standard deviation of last 'period' closes
    squared_diff = [(x - sma) ** 2 for x in closes[-period:]]
    variance = sum(squared_diff) / period
    std = variance ** 0.5
    
    upper = sma + (std * std_dev)
    lower = sma - (std * std_dev)
    
    return upper, sma, lower


def calculate_rsi_wilder(prices: list, period: int = 14) -> float:
    """
    RSI with Wilder smoothing (CORRECT implementation).
    
    Original code used SMA for avg gain/loss which is incorrect.
    Standard RSI uses Wilder's exponential smoothing:
    
    avg_gain = (prev_avg_gain * (period-1) + current_gain) / period
    
    This produces smoother RSI values that match TradingView, etc.
    """
    if len(prices) < period + 1:
        return 50.0  # Neutral if insufficient data
    
    # Calculate price changes
    changes = [prices[i] - prices[i-1] for i in range(1, len(prices))]
    
    gains = [max(c, 0) for c in changes]
    losses = [abs(min(c, 0)) for c in changes]
    
    # First average using SMA
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    
    # Wilder smoothing for remaining values
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    
    if avg_loss == 0:
        return 100.0
    
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    
    return rsi


def calculate_atr(candles: list, period: int = 14) -> Optional[float]:
    """
    Average True Range with Wilder smoothing.
    
    Candle format: [time, open, high, low, close, vwap, volume, count]
    """
    if len(candles) < period + 1:
        return None
    
    true_ranges = []
    for i in range(1, len(candles)):
        high = float(candles[i][2])
        low = float(candles[i][3])
        prev_close = float(candles[i-1][4])
        
        tr = max(
            high - low,
            abs(high - prev_close),
            abs(low - prev_close)
        )
        true_ranges.append(tr)
    
    # Use Wilder smoothing (same as RSI)
    atr = sum(true_ranges[:period]) / period
    for tr in true_ranges[period:]:
        atr = (atr * (period - 1) + tr) / period
    
    return atr


def calculate_adx(candles: list, period: int = 14) -> float:
    """
    Average Directional Index (CORRECT implementation).
    
    Original code returned DX (single period directional index).
    ADX is the smoothed AVERAGE of DX over time.
    
    Steps:
    1. Calculate True Range (TR)
    2. Calculate +DM and -DM (directional movement)
    3. Smooth TR, +DM, -DM using Wilder smoothing
    4. Calculate +DI and -DI from smoothed values
    5. Calculate DX from +DI and -DI
    6. Smooth DX to get ADX
    
    Candle format: [time, open, high, low, close, vwap, volume, count]
    """
    if len(candles) < period * 2:
        return 50.0  # Neutral if insufficient data
    
    plus_dm_list = []
    minus_dm_list = []
    tr_list = []
    
    for i in range(1, len(candles)):
        high = float(candles[i][2])
        low = float(candles[i][3])
        prev_high = float(candles[i-1][2])
        prev_low = float(candles[i-1][3])
        prev_close = float(candles[i-1][4])
        
        # True Range
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        tr_list.append(tr)
        
        # Directional Movement
        up_move = high - prev_high
        down_move = prev_low - low
        
        # +DM: Up move is greater than down move AND positive
        plus_dm = up_move if (up_move > down_move and up_move > 0) else 0
        # -DM: Down move is greater than up move AND positive  
        minus_dm = down_move if (down_move > up_move and down_move > 0) else 0
        
        plus_dm_list.append(plus_dm)
        minus_dm_list.append(minus_dm)
    
    def wilder_smooth(data: list, period: int) -> list:
        """Apply Wilder smoothing to a data series"""
        if len(data) < period:
            return []
        
        # First value is sum of first 'period' values
        smoothed = sum(data[:period])
        result = [smoothed]
        
        # Subsequent values use Wilder formula
        for val in data[period:]:
            smoothed = smoothed - (smoothed / period) + val
            result.append(smoothed)
        
        return result
    
    smoothed_tr = wilder_smooth(tr_list, period)
    smoothed_plus_dm = wilder_smooth(plus_dm_list, period)
    smoothed_minus_dm = wilder_smooth(minus_dm_list, period)
    
    if not smoothed_tr:
        return 50.0
    
    # Calculate +DI, -DI, and DX for each smoothed value
    dx_list = []
    for i in range(len(smoothed_tr)):
        if smoothed_tr[i] == 0:
            dx_list.append(0)
            continue
        
        plus_di = 100 * smoothed_plus_dm[i] / smoothed_tr[i]
        minus_di = 100 * smoothed_minus_dm[i] / smoothed_tr[i]
        
        di_sum = plus_di + minus_di
        if di_sum == 0:
            dx_list.append(0)
        else:
            dx = 100 * abs(plus_di - minus_di) / di_sum
            dx_list.append(dx)
    
    if len(dx_list) < period:
        return 50.0
    
    # ADX = Smoothed average of DX (using Wilder smoothing)
    adx = sum(dx_list[:period]) / period
    for dx in dx_list[period:]:
        adx = (adx * (period - 1) + dx) / period
    
    return adx


def calculate_macd(prices: list, fast: int = 12, slow: int = 26, signal: int = 9) -> tuple:
    """
    Calculate MACD (Moving Average Convergence Divergence).
    
    Returns:
        (macd_line, signal_line, histogram)
    """
    if len(prices) < slow + signal:
        return None, None, None
    
    # Calculate EMAs
    def ema_series(data, period):
        """Calculate EMA for entire series"""
        multiplier = 2 / (period + 1)
        ema = [sum(data[:period]) / period]  # First value is SMA
        
        for price in data[period:]:
            ema.append((price - ema[-1]) * multiplier + ema[-1])
        
        return ema
    
    # We need to align the series properly
    fast_ema = ema_series(prices, fast)
    slow_ema = ema_series(prices, slow)
    
    # MACD line = Fast EMA - Slow EMA (aligned from slow period start)
    offset = slow - fast
    macd_line = []
    for i in range(len(slow_ema)):
        macd_line.append(fast_ema[i + offset] - slow_ema[i])
    
    if len(macd_line) < signal:
        return None, None, None
    
    # Signal line = EMA of MACD line
    signal_ema = ema_series(macd_line, signal)
    
    # Histogram = MACD - Signal (use last values)
    macd_current = macd_line[-1]
    signal_current = signal_ema[-1]
    histogram = macd_current - signal_current
    
    return macd_current, signal_current, histogram


def calculate_ema_value(prices: list, period: int) -> Optional[float]:
    """
    Calculate current EMA value.
    """
    if len(prices) < period:
        return None
    
    multiplier = 2 / (period + 1)
    ema = sum(prices[:period]) / period
    
    for price in prices[period:]:
        ema = (price - ema) * multiplier + ema
    
    return ema


def get_all_indicators(candles: list, config: dict) -> dict:
    """
    Calculate all indicators for analysis.
    
    Args:
        candles: OHLC data
        config: CONFIG dict with indicator parameters
    
    Returns:
        Dict with all indicator values
    """
    if not candles or len(candles) < 100:
        return {}
    
    closes = [float(c[4]) for c in candles]
    current_price = closes[-1]
    
    bb_upper, bb_middle, bb_lower = calculate_bollinger_bands(
        closes, 
        config.get('BB_PERIOD', 20), 
        config.get('BB_STD', 2.0)
    )
    
    rsi = calculate_rsi_wilder(closes, config.get('RSI_PERIOD', 14))
    adx = calculate_adx(candles, config.get('ADX_PERIOD', 14))
    atr = calculate_atr(candles, config.get('ATR_PERIOD', 14))
    
    # New indicators for trend-following strategy
    ema_50 = calculate_ema_value(closes, 50)
    macd_line, macd_signal, macd_histogram = calculate_macd(closes, 12, 26, 9)
    
    return {
        'price': current_price,
        'bb_upper': bb_upper,
        'bb_middle': bb_middle,
        'bb_lower': bb_lower,
        'rsi': rsi,
        'adx': adx,
        'atr': atr,
        'ema_50': ema_50,
        'macd_line': macd_line,
        'macd_signal': macd_signal,
        'macd_histogram': macd_histogram,
    }
