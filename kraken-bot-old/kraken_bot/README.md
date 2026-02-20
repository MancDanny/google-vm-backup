# Kraken Spot Margin Bot - Gemini Strategy

A mean reversion cryptocurrency trading bot for Kraken's spot margin trading.

## Strategy

**Entry Conditions (LONG):**
- Price at or below lower Bollinger Band
- RSI below 30 (oversold)
- ADX below 25 (ranging market, not trending)

**Entry Conditions (SHORT):**
- Price at or above upper Bollinger Band
- RSI above 70 (overbought)
- ADX below 25 (ranging market)

**Exit Conditions:**
1. **Take Profit:** Price returns to middle Bollinger Band
2. **Stop Loss:** Price moves against position by ATR × 1.5
3. **Time Stop:** Position held for 16 candles (4 hours on 15m timeframe)

## Improvements Over Original

This refactored version fixes several critical issues:

### 🔒 Security
- **Environment variables** for all credentials (never hardcoded)
- Credentials stored outside code repository

### 🔧 Bug Fixes
- **Order confirmation:** Positions only tracked after fill is confirmed
- **Correct RSI:** Uses Wilder smoothing (matches TradingView)
- **Correct ADX:** Returns smoothed ADX, not single-period DX
- **Time-based candle counting:** Uses actual elapsed time, not loop iterations
- **Thread safety:** All state access uses locks

### 🚀 Reliability
- **State persistence:** Survives crashes, loads on restart
- **Rate limiting:** Respects Kraken API limits
- **Async notifications:** Email sending doesn't block trading
- **Proper logging:** Full audit trail in log file

### 📈 Strategy Improvements
- **Signal ranking:** Best signal wins (by extremity score)
- **Pending order tracking:** Handles unfilled orders properly
- **Kraken sync:** Periodic check against actual exchange positions

## Setup

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your values:

```bash
cp .env.example .env
# Edit .env with your credentials
source .env
```

**Required:**
- `KRAKEN_API_KEY` - From Kraken API settings
- `KRAKEN_API_SECRET` - From Kraken API settings

**Optional (for email notifications):**
- `EMAIL_FROM` - Your Gmail address
- `EMAIL_PASSWORD` - Gmail App Password (not regular password)
- `EMAIL_TO` - Where to send notifications

### 3. Kraken API Key Permissions

Create API key at https://www.kraken.com/u/security/api with:
- ✅ Query Funds
- ✅ Query Open Orders & Trades
- ✅ Query Closed Orders & Trades
- ✅ Create & Modify Orders

### 4. Run

```bash
python main.py
```

Dashboard available at: http://localhost:5000

## File Structure

```
kraken_bot/
├── main.py          # Entry point, trading loop
├── config.py        # Configuration from environment
├── state.py         # Thread-safe state persistence
├── kraken_api.py    # Kraken API wrapper with rate limiting
├── indicators.py    # Technical indicators (corrected)
├── trading.py       # Trading logic, order management
├── notifications.py # Async email notifications
├── dashboard.py     # Flask web dashboard
├── requirements.txt # Python dependencies
├── .env.example     # Environment template
└── README.md        # This file
```

## Configuration

Edit `config.py` to adjust trading parameters:

| Parameter | Default | Description |
|-----------|---------|-------------|
| `LEVERAGE` | 3 | Margin leverage |
| `POSITION_SIZE_PERCENT` | 25 | % of balance per position |
| `MAX_POSITIONS` | 2 | Maximum concurrent positions |
| `TIMEFRAME` | 15 | Candle timeframe (minutes) |
| `MAX_HOLD_CANDLES` | 16 | Time stop (candles) |
| `BB_PERIOD` | 20 | Bollinger Band period |
| `BB_STD` | 2.0 | Bollinger Band std dev |
| `RSI_PERIOD` | 14 | RSI period |
| `RSI_OVERSOLD` | 30 | RSI oversold threshold |
| `RSI_OVERBOUGHT` | 70 | RSI overbought threshold |
| `ADX_PERIOD` | 14 | ADX period |
| `ADX_THRESHOLD` | 25 | ADX max for entry |
| `ATR_PERIOD` | 14 | ATR period |
| `ATR_STOP_MULTIPLIER` | 1.5 | Stop loss = ATR × this |

## Dashboard

Access at http://localhost:5000

Features:
- Real-time balance and P&L
- Open positions with unrealized P&L
- Pending orders awaiting fill
- Market summary (price, RSI, ADX, signals)
- Trade history
- Start/Stop bot control

## Logs

- `kraken_bot.log` - Full activity log
- `bot_state.json` - Persisted state (positions, trades, P&L)

## ⚠️ Disclaimer

This software is for educational purposes. Trading cryptocurrency involves substantial risk of loss. Use at your own risk. The authors are not responsible for any financial losses.

## License

MIT
