"""
KrakenAI Trader — Configuration
All trading rules, API settings, and constants
"""

import os
from dataclasses import dataclass, field
from typing import List

# Paper trading mode — simulates orders, no real money
PAPER_TRADING = True


# ============================================================
# API KEYS — Set these as environment variables on your VM
# ============================================================
KRAKEN_API_KEY = os.getenv("KRAKEN_API_KEY", "")
KRAKEN_API_SECRET = os.getenv("KRAKEN_API_SECRET", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# ============================================================
# SERVER SETTINGS
# ============================================================
API_HOST = "0.0.0.0"
API_PORT = 8080
DATABASE_PATH = "trading_data.db"

# ============================================================
# TRADING PAIRS TO MONITOR
# ============================================================
TRADING_PAIRS = [
    "SOL/USD",
    "ETH/USD",
    "AVAX/USD",
    "LINK/USD",
]

# Kraken WebSocket pair names (different format)
WS_PAIR_MAP = {
    "SOL/USD": "SOL/USD",
    "XRP/USD": "XRP/USD",
    "LINK/USD": "LINK/USD",
    "ADA/USD": "ADA/USD",
    "LTC/USD": "LTC/USD",
    "AVAX/USD": "AVAX/USD",
    "ETH/USD": "ETH/USD",
}

# Kraken REST API pair names
REST_PAIR_MAP = {
    "SOL/USD": "SOLUSD",
    "XRP/USD": "XXRPZUSD",
    "LINK/USD": "LINKUSD",
    "ADA/USD": "ADAUSD",
    "LTC/USD": "XLTCZUSD",
    "AVAX/USD": "AVAXUSD",
    "ETH/USD": "XETHZUSD",
}

# ============================================================
# TRADING RULES — HARDCODED SAFETY RAILS
# ============================================================
@dataclass
class TradingRules:
    # Position sizing
    max_position_pct: float = 1.0          # 100% of available balance
    max_leverage_short: int = 10
    max_leverage_long: int = 1             # Cannot leverage longs

    # Risk management
    max_loss_per_trade: float = 6.0        # USD
    max_daily_loss: float = 15.0           # USD
    max_concurrent_positions: int = 1
    max_position_duration_hours: float = 14.0

    # Trade quality
    min_rr_ratio: float = 1.0             # Minimum reward:risk
    min_claude_confidence: float = 0.5     # 0.0 to 1.0

    # News events
    close_before_news_minutes: int = 60    # Auto-close 1hr before major news

    # Profit targets
    target_profit_min: float = 4.0         # USD
    target_profit_max: float = 6.0         # USD
    max_stop_loss: float = 6.0             # USD

    # Trailing stop — lock in profits as trade moves in our favour
    trailing_breakeven_trigger: float = 2.0    # Move SL to entry when profit hits $2
    trailing_lock1_trigger: float = 3.5        # Move SL to lock $1.50 profit at $3.50
    trailing_lock1_amount: float = 1.5         # Lock this much profit at lock1
    trailing_lock2_trigger: float = 5.0        # Move SL to lock $3.00 profit at $5
    trailing_lock2_amount: float = 3.0         # Lock this much profit at lock2

    # Stale order management
    stale_order_timeout_minutes: float = 30.0  # Cancel unfilled limits after this

    # Preferred strategy
    preferred_direction: str = "short"     # short bias due to leverage availability
    preferred_entry_type: str = "limit"    # limit orders at key levels

RULES = TradingRules()

# ============================================================
# INDICATOR SETTINGS
# ============================================================
@dataclass
class IndicatorSettings:
    rsi_period: int = 14
    bb_period: int = 20
    bb_std: float = 2.0
    ema_fast: int = 20
    ema_slow: int = 50
    volume_ma_period: int = 20

INDICATORS = IndicatorSettings()

# ============================================================
# TIMEFRAMES
# ============================================================
TIMEFRAMES = {
    "15m": {"seconds": 900, "candles_to_keep": 200},
    "1h": {"seconds": 3600, "candles_to_keep": 200},
    "4h": {"seconds": 14400, "candles_to_keep": 200},
    "1d": {"seconds": 86400, "candles_to_keep": 100},
    "1w": {"seconds": 604800, "candles_to_keep": 52},
}

# ============================================================
# TIER 1 TRIGGER CONDITIONS
# ============================================================
@dataclass
class TriggerConditions:
    # Price proximity to key levels (percentage)
    ma_proximity_pct: float = 0.5          # Within 0.5% of MA
    bb_proximity_pct: float = 0.3          # Within 0.3% of BB band

    # RSI thresholds
    rsi_oversold: float = 30.0
    rsi_overbought: float = 70.0
    rsi_midline_cross: float = 50.0

    # Order book imbalance
    orderbook_imbalance_ratio: float = 1.5  # 1.5:1 buy:sell or sell:buy

    # P&L change trigger (when position open)
    pnl_change_trigger: float = 3.0         # USD

    # Polling intervals
    price_poll_seconds: int = 60
    orderbook_poll_seconds: int = 60
    tier2_cooldown_seconds: int = 900        # Min 5 min between Claude calls

TRIGGERS = TriggerConditions()

# ============================================================
# CLAUDE AI SETTINGS
# ============================================================
# ── Model Selection (toggle in app or here) ──────────────
# Options: "haiku" ($1/$5), "sonnet" ($3/$15), "opus" ($5/$25)
CLAUDE_TIER = os.getenv("CLAUDE_TIER", "sonnet")

CLAUDE_MODELS = {
    "haiku": {
        "model": "claude-haiku-4-5-20251001",
        "input_cost_per_mtok": 1.00,
        "output_cost_per_mtok": 5.00,
    },
    "sonnet": {
        "model": "claude-sonnet-4-5-20250929",
        "input_cost_per_mtok": 3.00,
        "output_cost_per_mtok": 15.00,
    },
    "opus": {
        "model": "claude-opus-4-6",
        "input_cost_per_mtok": 5.00,
        "output_cost_per_mtok": 25.00,
    },
}

CLAUDE_MODEL = CLAUDE_MODELS[CLAUDE_TIER]["model"]
CLAUDE_INPUT_COST = CLAUDE_MODELS[CLAUDE_TIER]["input_cost_per_mtok"]
CLAUDE_OUTPUT_COST = CLAUDE_MODELS[CLAUDE_TIER]["output_cost_per_mtok"]
CLAUDE_MAX_TOKENS = 1024

CLAUDE_SYSTEM_PROMPT = """You are an aggressive cryptocurrency scalp trader. Your job is to find and execute quick $4-6 profit trades on Kraken.

SETUP:
- Balance: Check the provided balance in the analysis request below
- SHORT ONLY (strongly preferred): 10x leverage, $4-6 target profit
- LONG: Only if confidence >= 0.85 AND clear support bounce. 1x spot, no leverage.
- Target: $4-6 profit per trade, max $6 loss
- Duration: Minutes to hours, never hold overnight
- One position at a time

CRITICAL — SHORT BIAS:
- Default to SHORT. You need a reason NOT to short, not a reason TO short.
- At 10x leverage a 0.3% move = $6 profit. Longs need 6% for the same result.
- Only consider longs at extremely strong support with RSI < 25 and volume spike.
- If the setup is ambiguous, SHORT or NO TRADE. Never long on ambiguity.

DECISION FRAMEWORK — BE DECISIVE:
- You are called because Tier 1 indicators already flagged this pair. Decide YES or NO.
- If 3+ indicators align across 2+ timeframes, TAKE THE TRADE.
- Don't reject trades just because one timeframe conflicts — minor conflicts are normal.
- Confidence 0.5+ means trade. Below 0.5 means no trade.

ENTRY RULES:
- Use LIMIT orders at key levels: MAs, BB bands, S/R zones, trendlines
- Entry MUST be at or very near resistance (shorts) or support (longs)
- DO NOT place entries mid-range between S/R levels
- If price is already AT resistance and momentum confirms, use MARKET order
- Suggest a specific price for limit orders, not just "current price"

STOP LOSS:
- Place at a meaningful technical level (beyond next resistance for shorts, below support for longs)
- Minimum 0.3% from entry for shorts, 0.5% for longs
- Max $6 loss — the system auto-sizes position accordingly

TAKE PROFIT:
- Target $4-6 profit — take profit quickly, don't get greedy
- Shorts: TP at next support level below entry
- Longs: TP at next resistance level above entry
- If R:R is good but TP would only yield $3, still take the trade

GOOD SHORT SETUPS:
- RSI overbought (>65) at upper BB or EMA resistance
- Price rejected from 4H EMA20/50 with bearish 15m candle
- Multiple BB bands converging at resistance
- Rising wedge / bearish divergence on 1H+
- Order book showing heavy sell wall / thin bids

RESPOND WITH JSON ONLY:
{
  "action": "place_short" | "place_long" | "close_position" | "cancel_order" | "hold" | "no_trade",
  "pair": "SOL/USD",
  "confidence": 0.0-1.0,
  "entry_price": 185.50,
  "entry_type": "limit" | "market",
  "stop_loss": 187.00,
  "take_profit": 183.00,
  "leverage": 10,
  "reasoning": "Brief explanation",
  "exit_before_utc": "2026-02-18T18:00:00Z",
  "alerts": ["any warnings"]
}"""

# ============================================================
# NOTIFICATION SETTINGS
# ============================================================
FCM_TOPIC = "kraken_trades"

# ============================================================
# ECONOMIC CALENDAR — Major events to watch
# Manually updated or fetched from API
# ============================================================
MAJOR_NEWS_KEYWORDS = [
    "FOMC",
    "Fed Minutes",
    "CPI",
    "PCE",
    "NFP",
    "Non-Farm Payrolls",
    "GDP",
    "Interest Rate Decision",
    "Powell",
    "Employment",
    "Inflation",
]
