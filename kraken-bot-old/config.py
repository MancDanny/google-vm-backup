# config.py - Configuration management
import os

CONFIG = {
    # API credentials from environment variables (NEVER hardcode these!)
    'API_KEY': os.environ.get('KRAKEN_API_KEY', ''),
    'API_SECRET': os.environ.get('KRAKEN_API_SECRET', ''),
    'BASE_URL': 'https://api.kraken.com',
    
    # Email credentials from environment variables
    'EMAIL_FROM': os.environ.get('EMAIL_FROM', ''),
    'EMAIL_PASSWORD': os.environ.get('EMAIL_PASSWORD', ''),
    'EMAIL_TO': os.environ.get('EMAIL_TO', ''),
    
    # Trading parameters
    'LEVERAGE': 3,
    'POSITION_SIZE_PERCENT': 25,
    'MAX_POSITIONS': 2,
    'ACCOUNT_STOP_BALANCE': 35,
    'TIMEFRAME': 15,  # minutes
    'MAX_HOLD_CANDLES': 16,
    'PAIRS': ['ETHUSD', 'XBTUSD', 'ADAUSD', 'MATICUSD', 'XRPUSD', 'DOGEUSD'],
    
    # Indicator parameters
    'BB_PERIOD': 20,
    'BB_STD': 2.0,
    'RSI_PERIOD': 14,
    'RSI_OVERSOLD': 30,
    'RSI_OVERBOUGHT': 70,
    'ADX_PERIOD': 14,
    'ADX_THRESHOLD': 25,
    'ATR_PERIOD': 14,
    'ATR_STOP_MULTIPLIER': 1.5,
    
    # Rate limiting - Kraken allows ~15 calls/minute for private endpoints
    'API_CALL_INTERVAL': 1.0,  # Minimum seconds between API calls
    'CHECK_INTERVAL_DIVISOR': 12,  # Check 12 times per candle period (~75 seconds)
    
    # State persistence
    'STATE_FILE': 'bot_state.json',
    
    # Order management
    'ORDER_TIMEOUT_SECONDS': 30,  # Cancel unfilled limit orders after this time
    'MIN_ORDER_MARGIN': 1.1,  # 10% margin above minimum order size
}

def validate_config():
    """Check if required credentials are configured"""
    issues = []
    
    if not CONFIG['API_KEY']:
        issues.append("KRAKEN_API_KEY not set")
    if not CONFIG['API_SECRET']:
        issues.append("KRAKEN_API_SECRET not set")
    
    return issues

def print_config():
    """Print configuration (without secrets)"""
    print(f"Strategy: BB + RSI (Wilder) + ADX Mean Reversion")
    print(f"Leverage: {CONFIG['LEVERAGE']}x")
    print(f"Timeframe: {CONFIG['TIMEFRAME']} minutes")
    print(f"Pairs: {', '.join(CONFIG['PAIRS'])}")
    print(f"Max Positions: {CONFIG['MAX_POSITIONS']}")
    print(f"Position Size: {CONFIG['POSITION_SIZE_PERCENT']}%")
    print(f"Account Stop: ${CONFIG['ACCOUNT_STOP_BALANCE']}")
    print(f"BB: {CONFIG['BB_PERIOD']}/{CONFIG['BB_STD']}")
    print(f"RSI: {CONFIG['RSI_PERIOD']} ({CONFIG['RSI_OVERSOLD']}/{CONFIG['RSI_OVERBOUGHT']})")
    print(f"ADX Threshold: < {CONFIG['ADX_THRESHOLD']}")
    print(f"ATR Stop: {CONFIG['ATR_STOP_MULTIPLIER']}x")
