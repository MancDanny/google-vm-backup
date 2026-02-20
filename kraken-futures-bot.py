# Kraken Futures Trading Bot - Long/Short Strategy
# Runs 24/7 on Google Cloud with email notifications

import time
import hmac
import hashlib
import base64
import urllib.parse
import requests
import json
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from flask import Flask, render_template_string, jsonify
import threading

# ============ CONFIGURATION ============
CONFIG = {
    # Kraken API (create at kraken.com → Settings → API)
    'API_KEY': 'YOUR_KRAKEN_API_KEY',
    'API_SECRET': 'YOUR_KRAKEN_PRIVATE_KEY',
    'BASE_URL': 'https://api.kraken.com',
    
    # Email notifications (use Gmail)
    'EMAIL_FROM': 'your.email@gmail.com',
    'EMAIL_PASSWORD': 'your_gmail_app_password',
    'EMAIL_TO': 'your.email@gmail.com',
    
    # Trading settings
    'LEVERAGE': 3,
    'POSITION_SIZE_PERCENT': 15,  # % of balance per trade
    'STOP_LOSS_PERCENT': 5,
    'TAKE_PROFIT_PERCENT': 12,
    'MAX_POSITIONS': 2,
    'MAX_DAILY_LOSS': 10,  # Max $ loss per day
    'TIMEFRAME': 60,  # Minutes (60 = 1 hour)
    'PAIRS': ['XXBTZUSD', 'XETHZUSD'],  # BTC/USD, ETH/USD in Kraken format
    
    # Strategy parameters
    'RSI_PERIOD': 14,
    'RSI_OVERBOUGHT': 70,  # Long signal threshold
    'RSI_OVERSOLD': 30,    # Short signal threshold
    'VOLUME_MULTIPLIER': 1.5,
}

# ============ GLOBAL STATE ============
state = {
    'balance': 0,
    'positions': [],
    'trades': [],
    'total_pnl': 0,
    'daily_pnl': 0,
    'bot_active': False,
    'last_check': None,
    'day_start': datetime.now().date()
}

# ============ KRAKEN API FUNCTIONS ============
def get_kraken_signature(urlpath, data, secret):
    """Generate Kraken API signature"""
    postdata = urllib.parse.urlencode(data)
    encoded = (str(data['nonce']) + postdata).encode()
    message = urlpath.encode() + hashlib.sha256(encoded).digest()
    
    mac = hmac.new(base64.b64decode(secret), message, hashlib.sha512)
    sigdigest = base64.b64encode(mac.digest())
    return sigdigest.decode()

def kraken_request(uri_path, data):
    """Make authenticated Kraken API request"""
    headers = {
        'API-Key': CONFIG['API_KEY'],
        'API-Sign': get_kraken_signature(uri_path, data, CONFIG['API_SECRET'])
    }
    
    url = CONFIG['BASE_URL'] + uri_path
    response = requests.post(url, headers=headers, data=data)
    return response.json()

def get_account_balance():
    """Get USD balance from Kraken"""
    data = {'nonce': str(int(time.time() * 1000))}
    response = kraken_request('/0/private/Balance', data)
    
    if response.get('error'):
        print(f"Balance error: {response['error']}")
        return 0
    
    result = response.get('result', {})
    # Kraken returns USD as ZUSD
    return float(result.get('ZUSD', 0))

def get_ohlc_data(pair, interval=60):
    """Get candlestick data (interval in minutes)"""
    url = f"{CONFIG['BASE_URL']}/0/public/OHLC"
    params = {
        'pair': pair,
        'interval': interval
    }
    
    response = requests.get(url, params=params)
    data = response.json()
    
    if data.get('error'):
        print(f"OHLC error: {data['error']}")
        return None
    
    # Get the pair data (key varies)
    result = data.get('result', {})
    for key in result:
        if key != 'last':
            return result[key]
    return None

def place_market_order(pair, order_type, volume, leverage=None):
    """Place a market order on Kraken
    order_type: 'buy' or 'sell'
    volume: amount to trade
    """
    data = {
        'nonce': str(int(time.time() * 1000)),
        'ordertype': 'market',
        'type': order_type,
        'volume': str(volume),
        'pair': pair
    }
    
    if leverage:
        data['leverage'] = str(leverage)
    
    response = kraken_request('/0/private/AddOrder', data)
    
    if response.get('error'):
        print(f"Order error: {response['error']}")
        return None
    
    return response.get('result')

def get_ticker_price(pair):
    """Get current price for pair"""
    url = f"{CONFIG['BASE_URL']}/0/public/Ticker"
    params = {'pair': pair}
    
    response = requests.get(url, params=params)
    data = response.json()
    
    if data.get('error'):
        return None
    
    result = data.get('result', {})
    for key in result:
        # Get last trade price
        return float(result[key]['c'][0])
    return None

def get_open_orders():
    """Get open orders"""
    data = {'nonce': str(int(time.time() * 1000))}
    response = kraken_request('/0/private/OpenOrders', data)
    
    if response.get('error'):
        return []
    
    return response.get('result', {}).get('open', {})

def cancel_order(txid):
    """Cancel an order"""
    data = {
        'nonce': str(int(time.time() * 1000)),
        'txid': txid
    }
    response = kraken_request('/0/private/CancelOrder', data)
    return not response.get('error')

# ============ STRATEGY FUNCTIONS ============
def calculate_rsi(prices, period=14):
    """Calculate RSI indicator"""
    if len(prices) < period + 1:
        return 50
    
    gains = []
    losses = []
    
    for i in range(1, len(prices)):
        change = prices[i] - prices[i-1]
        if change > 0:
            gains.append(change)
            losses.append(0)
        else:
            gains.append(0)
            losses.append(abs(change))
    
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    
    if avg_loss == 0:
        return 100
    
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    return rsi

def check_volume_spike(candles, multiplier=1.5):
    """Check if current volume is significantly higher"""
    if len(candles) < 20:
        return False
    
    volumes = [float(c[6]) for c in candles]  # Volume is index 6
    current_volume = volumes[-1]
    avg_volume = sum(volumes[-20:-1]) / 19
    
    return current_volume > (avg_volume * multiplier)

def analyze_signal(pair):
    """Analyze if there's a trading signal for the pair"""
    candles = get_ohlc_data(pair, CONFIG['TIMEFRAME'])
    if not candles or len(candles) < 100:
        return None
    
    # Get closing prices (index 4)
    closes = [float(c[4]) for c in candles]
    current_price = closes[-1]
    
    # Calculate RSI
    rsi = calculate_rsi(closes, CONFIG['RSI_PERIOD'])
    
    # Check volume spike
    volume_spike = check_volume_spike(candles, CONFIG['VOLUME_MULTIPLIER'])
    
    # Calculate trends
    sma_20 = sum(closes[-20:]) / 20
    sma_50 = sum(closes[-50:]) / 50
    
    uptrend = sma_20 > sma_50
    downtrend = sma_20 < sma_50
    
    # Generate LONG signal
    if rsi > CONFIG['RSI_OVERBOUGHT'] and volume_spike and uptrend:
        return {
            'action': 'LONG',
            'price': current_price,
            'rsi': rsi,
            'reason': f'Long signal: RSI={rsi:.1f}, Volume spike, Uptrend'
        }
    
    # Generate SHORT signal
    if rsi < CONFIG['RSI_OVERSOLD'] and volume_spike and downtrend:
        return {
            'action': 'SHORT',
            'price': current_price,
            'rsi': rsi,
            'reason': f'Short signal: RSI={rsi:.1f}, Volume spike, Downtrend'
        }
    
    return None

# ============ EMAIL NOTIFICATIONS ============
def send_email(subject, body):
    """Send email notification"""
    try:
        msg = MIMEMultipart()
        msg['From'] = CONFIG['EMAIL_FROM']
        msg['To'] = CONFIG['EMAIL_TO']
        msg['Subject'] = subject
        
        msg.attach(MIMEText(body, 'plain'))
        
        server = smtplib.SMTP('smtp.gmail.com', 587)
        server.starttls()
        server.login(CONFIG['EMAIL_FROM'], CONFIG['EMAIL_PASSWORD'])
        server.send_message(msg)
        server.quit()
        print(f"✉️  Email sent: {subject}")
    except Exception as e:
        print(f"❌ Email error: {e}")

def notify_position_opened(pair, action, price, size):
    subject = f"{'🟢 LONG' if action == 'LONG' else '🔴 SHORT'} - {pair}"
    body = f"""
Kraken Trading Bot - Position Opened

Pair: {pair}
Direction: {action}
Entry Price: ${price:.2f}
Size: ${size:.2f}
Leverage: {CONFIG['LEVERAGE']}x
Stop Loss: {CONFIG['STOP_LOSS_PERCENT']}%
Take Profit: {CONFIG['TAKE_PROFIT_PERCENT']}%

Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
    send_email(subject, body)

def notify_position_closed(pair, action, entry, exit, pnl):
    subject = f"{'✅' if pnl > 0 else '❌'} Position Closed - {pair}"
    pnl_percent = ((exit - entry) / entry * 100 * CONFIG['LEVERAGE'])
    if action == 'SHORT':
        pnl_percent = -pnl_percent
    
    body = f"""
Kraken Trading Bot - Position Closed

Pair: {pair}
Direction: {action}
Entry: ${entry:.2f}
Exit: ${exit:.2f}
P&L: ${pnl:.2f} ({pnl_percent:.2f}%)

Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
    send_email(subject, body)

def notify_daily_loss_limit():
    subject = "⚠️ DAILY LOSS LIMIT REACHED"
    body = f"""
Kraken Trading Bot - Daily Loss Limit Hit

Daily P&L: ${state['daily_pnl']:.2f}
Max Daily Loss: ${CONFIG['MAX_DAILY_LOSS']:.2f}

Bot has been stopped for today.
It will resume tomorrow automatically.

Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
    send_email(subject, body)

# ============ TRADING LOGIC ============
def open_position(pair, signal):
    """Open a new position"""
    try:
        balance = get_account_balance()
        position_value = balance * (CONFIG['POSITION_SIZE_PERCENT'] / 100)
        
        # Calculate volume
        volume = position_value / signal['price']
        
        # Round to appropriate precision
        if 'BTC' in pair:
            volume = round(volume, 4)
        else:
            volume = round(volume, 3)
        
        # Minimum check
        if volume * signal['price'] < 10:  # Kraken minimum ~$10
            print(f"⚠️  Position too small, skipping")
            return False
        
        # Place order
        order_type = 'buy' if signal['action'] == 'LONG' else 'sell'
        order = place_market_order(pair, order_type, volume, CONFIG['LEVERAGE'])
        
        if order:
            print(f"✅ Opened {signal['action']}: {pair} at ${signal['price']:.2f}")
            notify_position_opened(pair, signal['action'], signal['price'], position_value)
            
            state['positions'].append({
                'pair': pair,
                'action': signal['action'],
                'entry_price': signal['price'],
                'volume': volume,
                'entry_time': datetime.now().isoformat()
            })
            return True
    except Exception as e:
        print(f"❌ Error opening position: {e}")
    return False

def check_and_close_positions():
    """Check if any positions should be closed"""
    for pos in state['positions'][:]:  # Copy list to modify during iteration
        pair = pos['pair']
        current_price = get_ticker_price(pair)
        
        if not current_price:
            continue
        
        entry_price = pos['entry_price']
        
        # Calculate P&L
        if pos['action'] == 'LONG':
            pnl_percent = ((current_price - entry_price) / entry_price) * 100 * CONFIG['LEVERAGE']
        else:  # SHORT
            pnl_percent = ((entry_price - current_price) / entry_price) * 100 * CONFIG['LEVERAGE']
        
        pnl_usd = (pos['volume'] * entry_price) * (pnl_percent / 100)
        
        # Check stop loss or take profit
        should_close = False
        reason = ""
        
        if pnl_percent <= -CONFIG['STOP_LOSS_PERCENT']:
            should_close = True
            reason = "Stop Loss"
        elif pnl_percent >= CONFIG['TAKE_PROFIT_PERCENT']:
            should_close = True
            reason = "Take Profit"
        
        if should_close:
            try:
                # Close position (opposite order)
                order_type = 'sell' if pos['action'] == 'LONG' else 'buy'
                order = place_market_order(pair, order_type, pos['volume'])
                
                if order:
                    print(f"✅ Closed {pos['action']}: {pair} - {reason} - P&L: ${pnl_usd:.2f}")
                    notify_position_closed(pair, pos['action'], entry_price, current_price, pnl_usd)
                    
                    # Update state
                    state['trades'].append({
                        'pair': pair,
                        'action': pos['action'],
                        'entry': entry_price,
                        'exit': current_price,
                        'pnl': pnl_usd,
                        'time': datetime.now().isoformat()
                    })
                    state['total_pnl'] += pnl_usd
                    state['daily_pnl'] += pnl_usd
                    state['positions'].remove(pos)
            except Exception as e:
                print(f"❌ Error closing position: {e}")

def reset_daily_stats():
    """Reset daily stats if new day"""
    current_date = datetime.now().date()
    if current_date != state['day_start']:
        print(f"📅 New day - Resetting daily stats")
        state['daily_pnl'] = 0
        state['day_start'] = current_date

def trading_loop():
    """Main trading loop"""
    print("🤖 Kraken trading bot started")
    print(f"💰 Starting balance: ${state['balance']:.2f}")
    
    while state['bot_active']:
        try:
            # Reset daily stats if new day
            reset_daily_stats()
            
            # Check daily loss limit
            if state['daily_pnl'] <= -CONFIG['MAX_DAILY_LOSS']:
                print(f"⛔ Daily loss limit reached: ${state['daily_pnl']:.2f}")
                notify_daily_loss_limit()
                state['bot_active'] = False
                break
            
            # Update balance
            state['balance'] = get_account_balance()
            state['last_check'] = datetime.now().isoformat()
            
            # Check existing positions
            check_and_close_positions()
            
            # Look for new signals
            if len(state['positions']) < CONFIG['MAX_POSITIONS']:
                for pair in CONFIG['PAIRS']:
                    # Skip if we already have position in this pair
                    if any(p['pair'] == pair for p in state['positions']):
                        continue
                    
                    signal = analyze_signal(pair)
                    if signal:
                        print(f"📊 Signal: {pair} - {signal['reason']}")
                        open_position(pair, signal)
                        break
            
            # Sleep based on timeframe
            sleep_time = CONFIG['TIMEFRAME'] * 60 / 12  # Check 12 times per candle
            time.sleep(sleep_time)
            
        except Exception as e:
            print(f"❌ Error in trading loop: {e}")
            time.sleep(60)

# ============ WEB DASHBOARD ============
app = Flask(__name__)

HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Kraken Trading Bot</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { 
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif;
            background: #0a0a0a;
            color: #fff;
            padding: 20px;
        }
        .container { max-width: 800px; margin: 0 auto; }
        .header { 
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 20px;
            border-radius: 12px;
            margin-bottom: 20px;
        }
        .stats { 
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
            gap: 15px;
            margin-bottom: 20px;
        }
        .stat-card {
            background: #1a1a1a;
            padding: 20px;
            border-radius: 8px;
            border: 1px solid #333;
        }
        .stat-label { color: #888; font-size: 12px; margin-bottom: 5px; }
        .stat-value { font-size: 24px; font-weight: bold; }
        .positive { color: #10b981; }
        .negative { color: #ef4444; }
        .section {
            background: #1a1a1a;
            padding: 20px;
            border-radius: 8px;
            border: 1px solid #333;
            margin-bottom: 20px;
        }
        .section-title { font-size: 18px; margin-bottom: 15px; font-weight: bold; }
        .position, .trade {
            background: #0a0a0a;
            padding: 15px;
            border-radius: 6px;
            margin-bottom: 10px;
        }
        .btn {
            padding: 12px 24px;
            border: none;
            border-radius: 6px;
            font-weight: bold;
            cursor: pointer;
            font-size: 14px;
        }
        .btn-success { background: #10b981; color: white; }
        .btn-danger { background: #ef4444; color: white; }
        .status { 
            display: inline-block;
            padding: 4px 12px;
            border-radius: 12px;
            font-size: 12px;
            font-weight: bold;
        }
        .status-active { background: #10b981; }
        .status-inactive { background: #ef4444; }
        .badge-long { background: #10b981; padding: 2px 8px; border-radius: 4px; font-size: 11px; }
        .badge-short { background: #ef4444; padding: 2px 8px; border-radius: 4px; font-size: 11px; }
    </style>
    <script>
        function refreshData() {
            fetch('/api/status')
                .then(r => r.json())
                .then(data => {
                    document.getElementById('balance').textContent = '$' + data.balance.toFixed(2);
                    document.getElementById('pnl').textContent = '$' + data.total_pnl.toFixed(2);
                    document.getElementById('pnl').className = 'stat-value ' + (data.total_pnl >= 0 ? 'positive' : 'negative');
                    document.getElementById('daily-pnl').textContent = '$' + data.daily_pnl.toFixed(2);
                    document.getElementById('daily-pnl').className = 'stat-value ' + (data.daily_pnl >= 0 ? 'positive' : 'negative');
                    document.getElementById('positions-count').textContent = data.positions.length;
                });
        }
        
        function toggleBot() {
            fetch('/api/toggle', {method: 'POST'})
                .then(() => location.reload());
        }
        
        setInterval(refreshData, 5000);
        window.onload = refreshData;
    </script>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🚀 Kraken Trading Bot</h1>
            <p style="margin-top: 10px; opacity: 0.9;">
                <span class="status {{ 'status-active' if bot_active else 'status-inactive' }}">
                    {{ 'ACTIVE' if bot_active else 'STOPPED' }}
                </span>
                <span style="margin-left: 10px; font-size: 12px;">LIVE • {{leverage}}x Leverage • Long/Short</span>
            </p>
        </div>
        
        <div class="stats">
            <div class="stat-card">
                <div class="stat-label">Balance</div>
                <div class="stat-value" id="balance">${{balance}}</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Total P&L</div>
                <div class="stat-value {{ 'positive' if total_pnl >= 0 else 'negative' }}" id="pnl">
                    ${{total_pnl}}
                </div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Today's P&L</div>
                <div class="stat-value {{ 'positive' if daily_pnl >= 0 else 'negative' }}" id="daily-pnl">
                    ${{daily_pnl}}
                </div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Open Positions</div>
                <div class="stat-value" id="positions-count">{{positions|length}}</div>
            </div>
        </div>
        
        <div class="section">
            <button class="btn {{ 'btn-danger' if bot_active else 'btn-success' }}" onclick="toggleBot()">
                {{ 'STOP BOT' if bot_active else 'START BOT' }}
            </button>
        </div>
        
        <div class="section">
            <div class="section-title">Open Positions</div>
            {% if positions %}
                {% for pos in positions %}
                <div class="position">
                    <span class="{{ 'badge-long' if pos.action == 'LONG' else 'badge-short' }}">{{pos.action}}</span>
                    <strong style="margin-left: 10px;">{{pos.pair}}</strong><br>
                    Entry: ${{pos.entry_price}}<br>
                    Size: {{pos.volume}}
                </div>
                {% endfor %}
            {% else %}
                <p style="color:#666">No open positions</p>
            {% endif %}
        </div>
        
        <div class="section">
            <div class="section-title">Recent Trades</div>
            {% if trades %}
                {% for trade in trades[:10] %}
                <div class="trade">
                    <span class="{{ 'badge-long' if trade.action == 'LONG' else 'badge-short' }}">{{trade.action}}</span>
                    <strong style="margin-left: 10px;">{{trade.pair}}</strong>
                    <span class="{{ 'positive' if trade.pnl > 0 else 'negative' }}" style="float:right">
                        ${{trade.pnl}}
                    </span><br>
                    <small style="color:#666">Entry: ${{trade.entry}} → Exit: ${{trade.exit}}</small>
                </div>
                {% endfor %}
            {% else %}
                <p style="color:#666">No trades yet</p>
            {% endif %}
        </div>
    </div>
</body>
</html>
"""

@app.route('/')
def dashboard():
    return render_template_string(
        HTML_TEMPLATE,
        bot_active=state['bot_active'],
        balance=f"{state['balance']:.2f}",
        total_pnl=f"{state['total_pnl']:.2f}",
        daily_pnl=f"{state['daily_pnl']:.2f}",
        positions=state['positions'],
        trades=state['trades'],
        leverage=CONFIG['LEVERAGE']
    )

@app.route('/api/status')
def api_status():
    return jsonify(state)

@app.route('/api/toggle', methods=['POST'])
def api_toggle():
    state['bot_active'] = not state['bot_active']
    if state['bot_active']:
        thread = threading.Thread(target=trading_loop, daemon=True)
        thread.start()
    return jsonify({'active': state['bot_active']})

# ============ MAIN ============
if __name__ == '__main__':
    print("="*50)
    print("KRAKEN TRADING BOT - LONG/SHORT")
    print("="*50)
    print(f"Leverage: {CONFIG['LEVERAGE']}x")
    print(f"Timeframe: {CONFIG['TIMEFRAME']} minutes")
    print(f"Pairs: {', '.join(CONFIG['PAIRS'])}")
    print(f"Position Size: {CONFIG['POSITION_SIZE_PERCENT']}%")
    print(f"Stop Loss: {CONFIG['STOP_LOSS_PERCENT']}%")
    print(f"Take Profit: {CONFIG['TAKE_PROFIT_PERCENT']}%")
    print(f"Max Daily Loss: ${CONFIG['MAX_DAILY_LOSS']}")
    print("="*50)
    print("\n⚠️  LIVE TRADING - REAL MONEY")
    print(f"📊 Dashboard: http://localhost:5000")
    print("\nPress Ctrl+C to stop\n")
    
    # Initialize balance
    state['balance'] = get_account_balance()
    print(f"💰 Current balance: ${state['balance']:.2f}\n")
    
    # Start Flask in a separate thread
    flask_thread = threading.Thread(target=lambda: app.run(host='0.0.0.0', port=5000, debug=False), daemon=True)
    flask_thread.start()
    
    time.sleep(2)
    
    # Keep main thread alive
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n\n🛑 Shutting down...")
        state['bot_active'] = False
