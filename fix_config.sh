#!/bin/bash
# === KrakenAI: Poll interval + stale orders + prompt tune + $6 TP ===
# Run: bash ~/fix_config.sh

set -e
cd ~/kraken-trader/backend

echo "📦 Backing up..."
cp config.py config.py.bak3
cp main.py main.py.bak3

# === PATCH 1: Config changes ===
echo "🔧 Patching config.py..."

python3 << 'PYEOF'
with open("config.py", "r") as f:
    content = f.read()

# 1a. Increase poll interval from 15s to 60s
content = content.replace(
    "price_poll_seconds: int = 15",
    "price_poll_seconds: int = 60"
)

# 1b. Change profit target to $6 max
content = content.replace(
    "target_profit_min: float = 6.0         # USD",
    "target_profit_min: float = 4.0         # USD"
)
content = content.replace(
    "target_profit_max: float = 10.0        # USD",
    "target_profit_max: float = 6.0         # USD"
)

# 1c. Reduce max loss to match tighter TP
content = content.replace(
    "max_loss_per_trade: float = 10.0       # USD",
    "max_loss_per_trade: float = 6.0        # USD"
)
content = content.replace(
    "max_stop_loss: float = 10.0            # USD",
    "max_stop_loss: float = 6.0             # USD"
)

# 1d. Lower min confidence to let more trades through
content = content.replace(
    "min_claude_confidence: float = 0.6     # 0.0 to 1.0",
    "min_claude_confidence: float = 0.5     # 0.0 to 1.0"
)

# 1e. Add stale order timeout setting
content = content.replace(
    "    # Preferred strategy",
    "    # Stale order management\n"
    "    stale_order_timeout_minutes: float = 30.0  # Cancel unfilled limits after this\n\n"
    "    # Preferred strategy"
)

# 1f. Update Claude system prompt
old_prompt = '''CLAUDE_SYSTEM_PROMPT = """You are an expert cryptocurrency scalp trader analyzing charts for short-term trades on Kraken Exchange.

TRADING CONTEXT:
- Trader: Dan, based in UK
- Balance: Check provided balance
- Leverage: 10x SHORT available. LONG has NO leverage (1x spot only).
- Target: $6-10 profit per trade, max $10 loss
- Duration: Max 14 hours per position
- Style: Quick scalps, get in and get out
- Can go LONG (1x, no leverage) or SHORT (up to 10x leverage)
- Prefer SHORT when trend is bearish (better R:R with leverage)
- Use LONG for clear oversold bounces at strong support
- Philosophy: Small losses, re-enter rather than holding losing positions

ANALYSIS APPROACH:
1. Check multi-timeframe alignment (Weekly → Daily → 4H → 1H → 15m)
2. Identify key S/R levels from MAs and BBs
3. Look for lower highs (short) or higher lows (long) patterns
4. Check RSI for momentum confirmation
5. Assess order book for buy/sell walls
6. Check for upcoming news events that could spike volatility

ENTRY RULES:
- ALWAYS suggest specific limit entry prices at key levels (MAs, BBs, S/R)
- NEVER suggest market orders mid-range
- Prefer shorting at resistance (4H orange MA, upper BB, previous support-turned-resistance)
- Entry must be at a level with clear invalidation (stop loss level)
- **DO NOT ENTER if a red candle (close < open) is touching or at the lower Bollinger band** — this indicates strong selling pressure that may continue
- Wait for price to stabilize or bounce away from the lower BB before considering long entries

STOP LOSS RULES — CRITICAL:
- Set stop loss at a MEANINGFUL TECHNICAL LEVEL first (below support, above resistance, beyond a key MA or BB)
- The SL must give the trade room to breathe — minimum 0.5% away from entry for longs, minimum 0.3% for shorts
- NEVER set SL just 1-2 ticks from entry to squeeze within the loss limit
- After placing SL at a technical level, the system will automatically size the position so max loss stays under $10
- You do NOT need to worry about position sizing — just set a technically sound SL

CRITICAL RULES:
- If no clear setup exists, respond with "no_trade"
- Minimum R:R of 1.5:1 (reward must be at least 1.5x the risk)
- Factor in Kraken margin fees (~0.02% per 4 hours)
- If a news event is within 2 hours, either avoid trade or set hard exit before it
- Be aggressive on entries — use market orders if a strong setup is confirmed and limit orders keep getting missed

You MUST respond with valid JSON only, no other text:
{
  "action": "place_short" | "place_long" | "close_position" | "modify_order" | "cancel_order" | "hold" | "no_trade",
  "pair": "SOL/USD",
  "confidence": 0.0-1.0,
  "entry_price": 85.75,
  "entry_type": "limit" | "market",
  "stop_loss": 87.00,
  "take_profit": 84.00,
  "leverage": 10,
  "reasoning": "Brief explanation",
  "exit_before_utc": "2026-02-18T18:00:00Z",
  "alerts": ["any warnings"]
}
"""'''

new_prompt = '''CLAUDE_SYSTEM_PROMPT = """You are an aggressive cryptocurrency scalp trader. Your job is to find and execute quick $4-6 profit trades on Kraken.

SETUP:
- Balance: ~$34 USD (check provided balance)
- SHORT: up to 10x leverage | LONG: 1x spot only (no leverage)
- Target: $4-6 profit per trade, max $6 loss
- Duration: Minutes to hours, never hold overnight
- One position at a time

DECISION FRAMEWORK — BE DECISIVE:
- You are called because Tier 1 indicators already flagged this pair. Your job is to decide YES or NO, not to hedge.
- If 3+ indicators align across 2+ timeframes, TAKE THE TRADE.
- Don't reject trades just because one timeframe conflicts — minor conflicts are normal.
- Confidence 0.5+ means trade. Below 0.5 means no trade.
- Prefer SHORT when price is at resistance or in a downtrend (10x leverage = better R:R)
- Prefer LONG only at strong, tested support with RSI oversold bounce confirmation
- If unsure between long and short, prefer short (leverage advantage)

ENTRY RULES:
- Use LIMIT orders at key levels: MAs, BB bands, S/R zones
- Entry should be at or very near a support/resistance level, not mid-range
- If price is already AT the level and momentum confirms, use MARKET order
- DO NOT wait for "perfect" setups — good enough with 1.5:1 R:R is tradeable
- DO NOT ENTER longs when a red candle is touching the lower BB (selling pressure)

STOP LOSS:
- Place at a meaningful technical level (beyond MA, BB, or S/R)
- Minimum 0.5% from entry for longs, 0.3% for shorts
- The system auto-sizes the position so max loss stays under $6
- Just pick the RIGHT level, don't worry about dollar amounts

TAKE PROFIT:
- Target $4-6 profit — take profit quickly, don't get greedy
- Place TP at next resistance (longs) or support (shorts)
- If the R:R is good but TP would only yield $3, still take the trade

WHAT MAKES A GOOD TRADE:
- RSI oversold (<30) at lower BB with volume spike = LONG
- RSI overbought (>70) at upper BB or EMA resistance = SHORT
- Price bouncing off 4H EMA20/50 with 15m confirmation = TRADE
- Multiple BB bands converging at same level = STRONG level
- Order book imbalance confirming direction = EXTRA confidence

RESPOND WITH JSON ONLY:
{
  "action": "place_short" | "place_long" | "close_position" | "cancel_order" | "hold" | "no_trade",
  "pair": "SOL/USD",
  "confidence": 0.0-1.0,
  "entry_price": 85.75,
  "entry_type": "limit" | "market",
  "stop_loss": 87.00,
  "take_profit": 84.00,
  "leverage": 10,
  "reasoning": "Brief explanation",
  "exit_before_utc": "2026-02-18T18:00:00Z",
  "alerts": ["any warnings"]
}
"""'''

content = content.replace(old_prompt, new_prompt, 1)

with open("config.py", "w") as f:
    f.write(content)

print("  ✅ config.py patched")
PYEOF

# === PATCH 2: Add stale order cancellation to main.py ===
echo "🔧 Patching main.py..."

python3 << 'PYEOF'
with open("main.py", "r") as f:
    content = f.read()

# Add stale order check after position sync in check_position_health
old = """        position = self.db.get_open_position()
        if not position:
            return

        pair = position["pair"]
        direction = position["direction"]"""

new = """        position = self.db.get_open_position()
        if not position:
            return

        pair = position["pair"]
        direction = position["direction"]
        pos_status = position.get("status", "open")

        # Cancel stale pending orders
        if pos_status == "pending":
            from datetime import datetime, timezone
            opened_at = datetime.fromisoformat(position["opened_at"])
            now = datetime.now(timezone.utc)
            minutes_waiting = (now - opened_at).total_seconds() / 60

            if minutes_waiting >= RULES.stale_order_timeout_minutes:
                kraken_order_id = position.get("kraken_order_id", "")
                if kraken_order_id:
                    logger.warning(f"Stale order {kraken_order_id} ({pair}) — {minutes_waiting:.0f}min unfilled. Cancelling.")
                    self.executor.cancel_order(kraken_order_id)
                    self.db.close_position(position["id"], 0, 0, "stale_order_cancelled")
                    try:
                        from telegram_bot import send_message
                        send_message(f"⏰ *Stale Order Cancelled*\\n{pair} limit order cancelled after {minutes_waiting:.0f} minutes unfilled.")
                    except Exception:
                        pass
                return"""

content = content.replace(old, new, 1)

with open("main.py", "w") as f:
    f.write(content)

print("  ✅ main.py patched")
PYEOF

# === Verify syntax ===
echo ""
echo "🔍 Verifying..."
python3 -c "
import ast
ast.parse(open('config.py').read())
print('  ✅ config.py — syntax OK')
ast.parse(open('main.py').read())
print('  ✅ main.py — syntax OK')
"

# === Restart ===
echo ""
echo "🔄 Restarting service..."
sudo systemctl restart kraken-trader
sleep 3

if sudo systemctl is-active --quiet kraken-trader; then
    echo "✅ Service running!"
    echo ""
    sudo journalctl -u kraken-trader --no-pager -n 10
else
    echo "❌ Failed! Rolling back..."
    cp config.py.bak3 config.py
    cp main.py.bak3 main.py
    sudo systemctl restart kraken-trader
    echo "🔙 Rolled back"
fi

echo ""
echo "=== CHANGES APPLIED ==="
echo "1. Poll interval: 15s → 60s (saves API costs)"
echo "2. Profit target: $4-6 per trade (was $6-10)"
echo "3. Max loss: $6 per trade (was $10)"  
echo "4. Stale orders: auto-cancel after 30 min unfilled"
echo "5. Claude prompt: more decisive, less overthinking"
echo "6. Min confidence: 0.6 → 0.5 (lets more trades through)"
