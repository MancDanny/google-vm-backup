# KrakenAI Trader — Architecture Document

## Overview

An Android app + Google Cloud VM backend that automates cryptocurrency trading on Kraken Exchange. The system uses Claude AI (via Anthropic API) to analyze multi-timeframe charts and make trading decisions, executing trades automatically via Kraken's API.

## System Architecture

```
┌─────────────────────┐     Push Notifications      ┌──────────────────────┐
│                     │◄────────────────────────────│                      │
│   Android App       │     REST API Calls          │   Google Cloud VM    │
│   (Frontend)        │────────────────────────────►│   (Backend Server)   │
│                     │◄────────────────────────────│                      │
│  • Live dashboard   │     JSON Responses          │  • Price monitor     │
│  • Trade history    │                             │  • Indicator calc    │
│  • Settings/config  │                             │  • Chart generator   │
│  • Push alerts      │                             │  • Claude AI brain   │
│  • Manual override  │                             │  • Kraken executor   │
│                     │                             │  • Alert system      │
└─────────────────────┘                             └──────────┬───────────┘
                                                               │
                                                    ┌──────────┴───────────┐
                                                    │                      │
                                              ┌─────┴─────┐    ┌─────────┴────────┐
                                              │ Kraken API │    │ Anthropic API    │
                                              │            │    │ (Claude Sonnet)  │
                                              │ • Prices   │    │                  │
                                              │ • Orders   │    │ • Chart analysis │
                                              │ • Balances │    │ • Trade signals  │
                                              │ • Order    │    │ • Risk mgmt      │
                                              │   book     │    │                  │
                                              └───────────┘    └──────────────────┘
```

## Two-Tier Decision System

### Tier 1 — Local Logic (Free, runs every 15 seconds)
Python script on VM calculates:
- RSI (14) across 15m, 1H, 4H, Daily, Weekly
- Bollinger Bands (20, 2) across all timeframes
- Moving Averages (20 EMA, 50 EMA)
- Price relative to key levels
- Order book depth/imbalance
- Volume analysis

**Triggers for Tier 2 (Claude) call:**
- Price approaches a key MA or BB level (within 0.5%)
- RSI crosses overbought/oversold thresholds
- Significant order book imbalance shift
- Position is open and P&L changes by >$3
- Every 4H candle close (for fresh analysis)
- Scheduled news events approaching (e.g., FOMC)

### Tier 2 — Claude AI Analysis (Costs tokens, triggered by Tier 1)
Sends to Claude:
- OHLCV data for 15m, 1H, 4H, Daily (last 50 candles each)
- Current indicator values (RSI, BB, MA positions)
- Order book depth summary
- Current position (if any) with entry, P&L, time held
- Economic calendar events in next 12 hours
- Trading rules/preferences as system prompt

Claude responds with structured JSON:
```json
{
  "action": "place_short" | "place_long" | "close_position" | "modify_order" | "cancel_order" | "hold" | "no_trade",
  "confidence": 0.0-1.0,
  "entry": 85.75,
  "stop_loss": 87.00,
  "take_profit": 84.00,
  "position_size_usd": 34.49,
  "leverage": 10,
  "reasoning": "4H orange MA rejection, lower high pattern, RSI rolling over from 55",
  "exit_before": "2026-02-18T18:00:00Z",
  "alerts": ["FOMC minutes at 19:00 GMT - close before this"]
}
```

## Trading Rules (Hardcoded)

These are non-negotiable safety rails:

| Rule | Value |
|------|-------|
| Max position size | 100% of available balance |
| Max leverage | 10x (short), 1x (long) |
| Max loss per trade | $10 |
| Max daily loss | $15 |
| Max concurrent positions | 1 |
| Max position duration | 14 hours |
| Min R:R ratio | 1:1 |
| Min Claude confidence | 0.6 |
| Auto-close before news events | 1 hour before |
| Pairs | SOL/USD, DOGE/USD, XRP/USD, LINK/USD, ADA/USD, LTC/USD, AVAX/USD, ETH/USD |

## Backend Components (Google Cloud VM — Python)

### 1. Price Monitor (`price_monitor.py`)
- Connects to Kraken WebSocket for real-time price feeds
- Stores OHLCV candles in SQLite (lightweight, fits 1GB RAM)
- Calculates indicators using `ta` library
- Runs Tier 1 logic every 15 seconds
- Triggers Tier 2 when conditions met

### 2. Chart Generator (`chart_generator.py`)
- Generates lightweight text-based chart summaries (not images, to save RAM)
- Formats OHLCV + indicator data into structured prompts for Claude
- Optional: Generate minimal PNG charts using `mplfinance` when needed

### 3. Claude Brain (`claude_brain.py`)
- System prompt with Dan's trading rules and preferences
- Sends structured market data to Claude Sonnet via Anthropic API
- Parses JSON response
- Validates against hardcoded safety rails
- Returns trade decision

### 4. Kraken Executor (`kraken_executor.py`)
- Places orders via Kraken REST API
- Manages open positions (monitors P&L, time held)
- Handles stop loss and take profit
- Closes positions when rules dictate

### 5. Notification Service (`notifications.py`)
- Firebase Cloud Messaging (FCM) for push notifications to Android app
- Sends alerts on: trade placed, trade closed, P&L updates, errors

### 6. API Server (`api_server.py`)
- Flask/FastAPI lightweight REST API
- Serves data to Android app
- Endpoints for settings, trade history, current status
- Authentication via API key

## Android App Components (Kotlin)

### Screens

1. **Dashboard (Main Screen)**
   - Current balance
   - Active position card (pair, entry, P&L, time remaining)
   - Market overview (prices of monitored pairs)
   - Last Claude analysis summary
   - Quick action buttons (close position, pause bot)

2. **Charts Screen**
   - Embedded TradingView lightweight widget or custom chart
   - Multi-timeframe selector
   - Indicator overlays
   - Entry/stop/TP lines drawn on chart

3. **Trade History**
   - List of all trades with P&L
   - Win rate, average profit, total P&L
   - Filters by pair, date, outcome

4. **Claude Log**
   - Every Claude analysis with reasoning
   - What it saw, what it decided, confidence level
   - Useful for learning and tuning

5. **Settings**
   - VM backend URL
   - Trading pairs to monitor
   - Risk parameters (max loss, leverage, position duration)
   - Auto-trade toggle vs notify-only mode
   - Notification preferences

### Push Notifications
- 🟢 Trade opened: "SHORT SOL/USD @ $85.75 | SL $87.00 | TP $84.00"
- 🔴 Trade closed: "SOL/USD closed @ $84.10 | +$6.40 profit"
- ⚠️ Warning: "FOMC minutes in 1hr — auto-closing position"
- 🧠 Claude: "Setup detected on DOGE/USD — 72% confidence short"

## Tech Stack

### Backend (VM)
- **Language:** Python 3.11
- **Packages:** krakenex, pykrakenapi, anthropic, ta, flask, firebase-admin, sqlite3, websocket-client
- **Database:** SQLite
- **Process Manager:** systemd (auto-restart on crash)

### Frontend (Android)
- **Language:** Kotlin
- **Min SDK:** 26 (Android 8.0)
- **UI:** Jetpack Compose (Material 3)
- **Networking:** Retrofit + OkHttp
- **Charts:** MPAndroidChart or AnyChart
- **Push:** Firebase Cloud Messaging
- **Architecture:** MVVM + Repository pattern

### Infrastructure
- **VM:** Google Cloud e2-micro (free tier)
- **OS:** Ubuntu 22.04 LTS
- **Push:** Firebase (free tier)
- **AI:** Anthropic Claude Sonnet API

## Cost Estimate

| Service | Monthly Cost |
|---------|-------------|
| Google Cloud VM (free tier) | $0 |
| Firebase Push (free tier) | $0 |
| Anthropic API (~50-100 Claude calls/day) | ~$15-30/month |
| **Total** | **~$15-30/month** |

## Build Order

### Phase 1 — Backend Core (Build First)
1. Price monitor + indicator calculations
2. Kraken API integration (read balance, place orders)
3. SQLite database for candle storage
4. Tier 1 logic (local trigger conditions)
5. Test with paper trading (log decisions, don't execute)

### Phase 2 — Claude Integration
6. Claude brain module with system prompt
7. Structured data formatting for Claude
8. JSON response parsing + safety validation
9. Wire Tier 1 triggers → Tier 2 Claude calls
10. Test: Claude makes decisions, logged but not executed

### Phase 3 — Live Execution
11. Wire Claude decisions → Kraken executor
12. Position management (stop loss, take profit, time exit)
13. Error handling and recovery
14. Notification service (Firebase)

### Phase 4 — Android App
15. Project setup (Kotlin, Jetpack Compose)
16. Dashboard screen
17. API client connecting to VM backend
18. Push notification receiver
19. Charts screen
20. Trade history + Claude log screens
21. Settings screen

### Phase 5 — Polish
22. Backtesting module
23. Performance analytics
24. Multi-pair scanning
25. Economic calendar integration

## File Structure

```
kraken-trader/
├── backend/
│   ├── main.py                 # Entry point, orchestrator
│   ├── config.py               # Configuration and constants
│   ├── price_monitor.py        # WebSocket price feeds + candle storage
│   ├── indicators.py           # Technical indicator calculations
│   ├── tier1_logic.py          # Local trigger conditions
│   ├── claude_brain.py         # Anthropic API integration
│   ├── kraken_executor.py      # Order placement and management
│   ├── notifications.py        # Firebase push notifications
│   ├── api_server.py           # REST API for Android app
│   ├── database.py             # SQLite operations
│   ├── economic_calendar.py    # News event tracking
│   ├── requirements.txt        # Python dependencies
│   └── trading_rules.json      # Configurable trading parameters
│
├── android/
│   └── KrakenAITrader/         # Android Studio project
│       ├── app/
│       │   └── src/main/
│       │       ├── java/.../
│       │       │   ├── ui/           # Compose screens
│       │       │   ├── data/         # API client, repositories
│       │       │   ├── model/        # Data classes
│       │       │   └── service/      # Push notification service
│       │       └── res/
│       └── build.gradle.kts
│
├── ARCHITECTURE.md             # This document
└── README.md                   # Setup guide
```
