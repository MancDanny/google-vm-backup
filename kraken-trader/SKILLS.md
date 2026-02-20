# KrakenAI Trader — Skills & Capabilities

## 🤖 System Overview
**KrakenAI Trader** is an autonomous cryptocurrency trading bot that combines traditional technical analysis with Claude AI decision-making to execute scalp trades on Kraken Pro.

**Trading Account:** Dan's Kraken Pro UK  
**Balance:** ~$34 USD  
**Strategy:** Short-biased scalping (10x leverage shorts, 1x spot longs)  
**Target:** $4-6 profit per trade, max $6 loss  
**Pairs:** SOL, DOGE, XRP, LINK, ADA, LTC, AVAX, ETH  

---

## 📊 Core Trading System

### 1. **Two-Tier Analysis Architecture**

#### **Tier 1: Technical Indicator Triggers**
- **Real-time monitoring** of 8 crypto pairs across 5 timeframes (15m, 1h, 4h, 1d, 1w)
- **Technical indicators calculated:**
  - RSI (14 period) — oversold (<30), overbought (>70)
  - Bollinger Bands (20 period, 2 std dev)
  - EMA Fast/Slow (20/50 period crossovers)
  - Volume MA (20 period)
  - Order book imbalance ratio (1.5:1 threshold)
  
- **Trigger conditions:**
  - Price within 0.5% of moving average
  - Price within 0.3% of Bollinger Band
  - RSI extreme levels or midline crosses
  - Order book wall imbalances
  - P&L changes of $3+ on open positions

#### **Tier 2: Claude AI Decision Layer**
- Triggered when Tier 1 flags 3+ indicators
- **Models available:**
  - **Haiku** ($1/$5 per MTok) — Fast, economical
  - **Sonnet** ($3/$15 per MTok) — Default, balanced
  - **Opus** ($5/$25 per MTok) — Maximum reasoning
  
- **Decision framework:**
  - Analyzes multi-timeframe confluence
  - Identifies key support/resistance levels
  - Calculates risk:reward ratios (minimum 1:1)
  - Returns JSON-formatted trade decisions with confidence scores

### 2. **Order Execution & Position Management**

#### **Order Types**
- **LIMIT orders** — Preferred at key technical levels (MAs, BBs, S/R zones)
- **MARKET orders** — Used when price is already at level with momentum confirmation
- Automatic stop-loss and take-profit attachment
- Stale order cancellation after 30 minutes unfilled

#### **Position Sizing**
- Automatically calculated from balance and leverage
- Max 100% of available balance per position
- Dynamic sizing to keep max loss under $6

#### **Risk Management**
- **Per-trade max loss:** $6 USD
- **Daily max loss:** $15 USD
- **Max concurrent positions:** 1
- **Max position duration:** 14 hours (no overnight holds)
- **Leverage rules:**
  - Shorts: up to 10x
  - Longs: 1x only (spot)

#### **Trailing Stop System**
- **$2 profit:** Move SL to breakeven
- **$3.50 profit:** Lock in $1.50 profit
- **$5 profit:** Lock in $3.00 profit
- Automatically adjusts stop loss as trade moves favorably

### 3. **Data Collection & Storage**

#### **Database (SQLite)**
- **Candles table:** OHLCV data for all pairs/timeframes
- **Indicators table:** Calculated technical indicators with timestamps
- **Positions table:** Complete trade history with P&L tracking
- **Order book logs:** Bid/ask wall tracking, imbalance ratios
- **Analysis logs:** Claude API calls, token usage, cost tracking
- **Telegram messages:** Notification history

#### **Market Data Fetching**
- Candle data refreshed every 60 seconds (rate-limited)
- Order book polled every 4 cycles (~60 seconds)
- Kraken REST API for OHLC, ticker, depth
- Automatic data cleanup (keeps last 200 candles per timeframe)

---

## 🛠️ Admin Agent Capabilities (Me!)

### **System Monitoring**
- ✅ Check bot status, balance, open positions
- ✅ View recent logs with filtering
- ✅ Monitor Claude API costs and token usage
- ✅ Check order status (pending, filled, cancelled)
- ✅ Validate service health

### **Order Management**
- ✅ List all open orders on Kraken
- ✅ Cancel specific orders by ID
- ✅ Force position sync with Kraken
- ✅ Emergency position closure

### **Code & Config Management**
- ✅ Read any file in the bot directory
- ✅ Edit code files (config.py, main.py, claude_brain.py, etc.)
- ✅ Modify trading rules and parameters
- ✅ Switch Claude models (haiku/sonnet/opus)
- ✅ Update system prompts and decision logic
- ✅ Automatic backups before file writes

### **Service Control**
- ✅ Restart kraken-trader systemd service
- ✅ Stop service for maintenance
- ✅ Verify restart success via log tailing
- ✅ Run bash commands on VM

### **Debugging & Troubleshooting**
- ✅ Diagnose API errors (Kraken, Anthropic)
- ✅ Fix Python syntax/logic errors
- ✅ Investigate failed trades
- ✅ Analyze P&L discrepancies
- ✅ Track down stale orders

### **Error Recovery**
- ✅ Auto-triggered on critical errors
- ✅ Emergency stop on runaway losses
- ✅ Notification via Telegram when intervention needed
- ✅ Rollback code changes if needed

---

## 📡 Integration & Notifications

### **Telegram Bot**
- Real-time trade notifications (entry, exit, P&L)
- Position status updates
- Error alerts and warnings
- Stale order cancellations
- Trailing stop adjustments
- Daily P&L summaries

### **Kraken API**
- Authenticated private endpoints for trading
- Public endpoints for market data
- Order placement with leverage support
- Balance and position tracking
- Order book depth analysis

### **Firebase Cloud Messaging**
- Push notifications to mobile app
- FCM topic: `kraken_trades`

---

## 🔧 Key Files & Modules

| File | Purpose |
|------|---------|
| `main.py` | Main orchestrator, continuous trading loop |
| `config.py` | All trading rules, API keys, safety parameters |
| `claude_brain.py` | Anthropic API integration, prompt building |
| `kraken_executor.py` | Kraken API wrapper, order execution |
| `tier1_logic.py` | Technical indicator trigger detection |
| `indicators.py` | RSI, Bollinger Bands, EMA calculations |
| `database.py` | SQLite database operations |
| `telegram_bot.py` | Telegram notifications and commands |
| `admin_agent.py` | Agent orchestration and tooling |
| `error_hook.py` | Exception handling and agent triggering |
| `order_manager.py` | Position lifecycle management |

---

## 🎯 Trading Strategy Profile

### **Preferred Setups**
1. **Short entries:**
   - RSI >70 at upper Bollinger Band
   - Price rejection at 4H EMA50 resistance
   - Order book showing heavy ask walls
   - Downtrend on higher timeframes

2. **Long entries:**
   - RSI <30 at lower Bollinger Band WITH volume spike
   - Bounce off tested support (4H EMA20)
   - Order book showing heavy bid walls
   - DO NOT enter on red candles touching lower BB (selling pressure)

3. **Exit conditions:**
   - Take profit at next major level ($4-6 target)
   - Stop loss at invalidation point (beyond MA/BB)
   - Time-based exit before 14 hours
   - Auto-close 60 minutes before major news (FOMC, CPI, NFP)

### **Risk Profile**
- Aggressive scalping with tight stops
- Short-biased (leverage advantage)
- Quick entries/exits (minutes to hours)
- NO overnight positions
- NO trades during major news events
- ONE position at a time

---

## 📈 Performance Tracking

### **Metrics Monitored**
- Total P&L (all-time, daily, per pair)
- Win rate percentage
- Average profit per trade
- Max drawdown
- Trade duration
- Claude API costs vs profits
- Fill rate on limit orders

### **Safety Constraints**
- Hard-coded in `config.py` RULES class
- Cannot be overridden by Claude
- Daily loss limit auto-pauses trading
- Max leverage enforced at order placement
- Position sizing capped at balance * leverage

---

## 🚀 Operational Flow

```
1. Bot starts → Initialize database, API clients
2. Continuous loop (every 15 seconds):
   ├─ Fetch candles for all pairs/timeframes
   ├─ Calculate indicators
   ├─ Check Tier 1 triggers
   ├─ If triggered → Call Claude for decision
   ├─ Validate decision against safety rules
   ├─ Execute order if approved
   ├─ Monitor open position health
   ├─ Check trailing stops
   ├─ Handle stale orders
   └─ Send Telegram updates
3. If error → Trigger admin agent
4. Graceful shutdown on SIGTERM/SIGINT
```

---

## 🔐 Security & Environment

### **API Keys (Environment Variables)**
- `KRAKEN_API_KEY` — Kraken Pro API key
- `KRAKEN_API_SECRET` — Kraken Pro API secret
- `ANTHROPIC_API_KEY` — Claude API key
- `FIREBASE_CREDS` — Firebase service account JSON path

### **VM Setup**
- Google Cloud Compute Engine (Ubuntu 20.04)
- Systemd service: `kraken-trader.service`
- Python 3.11 virtual environment
- Logs: `/home/danliamcorris/kraken-trader/backend/trader.log`
- Database: `trading_data.db` (SQLite)

---

## 💡 What I Can Help With

### **When Dan asks me to:**
- "Check the logs" → Pull recent service logs
- "Cancel that order" → Cancel specific Kraken order by ID
- "Restart the bot" → Restart systemd service
- "Why did it take that trade?" → Analyze Claude decision logs
- "Change the stop loss to $5" → Edit config.py and restart
- "Switch to Haiku model" → Update CLAUDE_TIER and restart
- "How much have we spent on Claude?" → Query analysis_log table
- "What's our win rate?" → Calculate from positions table
- "Fix this error" → Read logs, diagnose, patch code, restart

### **What I'll do automatically:**
1. **Always read before writing** (check current state)
2. **Make minimal, targeted changes** (no full rewrites)
3. **Restart service after code changes**
4. **Verify fix by checking logs**
5. **Provide clear summary of what was done**

---

## 📝 Notes & Limitations

### **Known Behaviors**
- Bot prefers limit orders at levels (95% of trades)
- Cancels unfilled limits after 30 minutes
- Will NOT trade if balance < $20
- Will NOT override hard-coded safety rules
- Syncs position with Kraken before each decision

### **Limitations**
- No WebSocket streaming (uses REST polling)
- No multi-position management
- No hedging strategies
- No options/futures (spot + margin only)
- Single exchange (Kraken only)

### **Future Enhancements**
- Real-time WebSocket price feeds
- Multi-timeframe backtesting
- Advanced stop strategies (volatility-based)
- Portfolio-level risk management
- ML-based indicator weighting

---

## 🏆 Success Metrics

**Target Performance:**
- 60%+ win rate
- $4-6 average profit per winner
- <$6 max loss per trade
- Claude API costs < 10% of profits
- <5% of orders expire unfilled

**Current Status:**
- Active monitoring 24/7 on Google Cloud
- Telegram notifications enabled
- Admin agent on standby for interventions
- Ready to trade within safety parameters

---

**Version:** 1.0  
**Last Updated:** February 2025  
**Maintained By:** Admin Agent (with oversight by Dan)

---

*This bot is designed to be profitable, safe, and transparent. All decisions are logged, all trades are tracked, and the admin agent (me!) is always available to help diagnose, fix, and optimize the system.*
