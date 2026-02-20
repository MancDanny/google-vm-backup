# dashboard.py - Flask web dashboard
import logging
from flask import Flask, render_template_string, jsonify
import threading

from config import CONFIG
from state import state
from kraken_api import get_ohlc_data, get_ticker_price
from indicators import calculate_rsi_wilder, calculate_adx
from trading import analyze_signal, calculate_candles_held

logger = logging.getLogger(__name__)

app = Flask(__name__)

# Disable Flask's default logging
log = logging.getLogger('werkzeug')
log.setLevel(logging.WARNING)


HTML_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
    <title>Kraken Spot Margin Bot</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta http-equiv="refresh" content="30">
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { 
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif;
            background: #0a0a0a;
            color: #fff;
            padding: 12px;
            line-height: 1.4;
        }
        .container { max-width: 900px; margin: 0 auto; }
        .header { 
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 12px 16px;
            border-radius: 8px;
            margin-bottom: 10px;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }
        .header h1 { font-size: 16px; }
        .header-right { text-align: right; }
        .status { 
            display: inline-block;
            padding: 2px 8px;
            border-radius: 8px;
            font-size: 10px;
            font-weight: bold;
        }
        .status-active { background: #10b981; }
        .status-inactive { background: #ef4444; }
        
        /* Strategy Info Box */
        .strategy-box {
            background: #1a1a1a;
            border: 1px solid #333;
            border-radius: 8px;
            padding: 10px 14px;
            margin-bottom: 12px;
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 10px;
            font-size: 11px;
        }
        .strategy-card {
            background: #0d0d0d;
            border-radius: 6px;
            padding: 8px 10px;
        }
        .strategy-card h3 {
            font-size: 11px;
            color: #888;
            margin-bottom: 4px;
            display: flex;
            align-items: center;
            gap: 6px;
        }
        .strategy-card .dot {
            width: 6px;
            height: 6px;
            border-radius: 50%;
        }
        .dot-blue { background: #3b82f6; }
        .dot-orange { background: #f59e0b; }
        .strategy-card ul {
            list-style: none;
            color: #aaa;
            font-size: 10px;
        }
        .strategy-card li { margin: 2px 0; }
        .strategy-card .label { color: #666; }
        
        .stats { 
            display: grid;
            grid-template-columns: repeat(5, 1fr);
            gap: 8px;
            margin-bottom: 12px;
        }
        .stat-card {
            background: #1a1a1a;
            padding: 10px;
            border-radius: 6px;
            border: 1px solid #333;
            text-align: center;
        }
        .stat-label { color: #888; font-size: 9px; text-transform: uppercase; margin-bottom: 2px; }
        .stat-value { font-size: 18px; font-weight: bold; }
        .positive { color: #10b981; }
        .negative { color: #ef4444; }
        .section {
            background: #1a1a1a;
            padding: 12px;
            border-radius: 6px;
            border: 1px solid #333;
            margin-bottom: 10px;
        }
        .section-title { font-size: 13px; margin-bottom: 8px; font-weight: 600; color: #ccc; }
        .position, .trade {
            background: #0a0a0a;
            padding: 10px;
            border-radius: 5px;
            margin-bottom: 6px;
        }
        .btn {
            padding: 8px 16px;
            border: none;
            border-radius: 5px;
            font-weight: 600;
            cursor: pointer;
            font-size: 12px;
            transition: opacity 0.2s;
        }
        .btn:hover { opacity: 0.85; }
        .btn-success { background: #10b981; color: white; }
        .btn-danger { background: #ef4444; color: white; }
        .badge { padding: 2px 6px; border-radius: 3px; font-size: 9px; font-weight: 600; }
        .badge-long { background: #10b981; }
        .badge-short { background: #ef4444; }
        .badge-pending { background: #f59e0b; }
        .badge-mr { background: #3b82f6; font-size: 8px; }
        .badge-tf { background: #f59e0b; font-size: 8px; }
        .warning { 
            background: #7c2d12; 
            border: 1px solid #f59e0b; 
            padding: 10px; 
            border-radius: 6px; 
            margin-bottom: 10px;
            font-size: 11px;
        }
        table { width: 100%; border-collapse: collapse; font-size: 11px; }
        th, td { padding: 6px; text-align: left; border-bottom: 1px solid #333; }
        th { color: #888; font-weight: 500; font-size: 10px; }
        .flex-between { display: flex; justify-content: space-between; align-items: center; }
        .text-muted { color: #666; font-size: 10px; }
        .mt-1 { margin-top: 4px; }
        .text-right { text-align: right; }
        
        @media (max-width: 600px) {
            .stats { grid-template-columns: repeat(3, 1fr); }
            .strategy-box { grid-template-columns: 1fr; }
        }
    </style>
    <script>
        function refreshData() {
            fetch('/api/status')
                .then(r => r.json())
                .then(data => {
                    document.getElementById('balance').textContent = '$' + data.balance.toFixed(2);
                    const pnlEl = document.getElementById('pnl');
                    pnlEl.textContent = '$' + (data.total_pnl >= 0 ? '+' : '') + data.total_pnl.toFixed(2);
                    pnlEl.className = 'stat-value ' + (data.total_pnl >= 0 ? 'positive' : 'negative');
                    document.getElementById('positions-count').textContent = data.positions.length;
                    document.getElementById('pending-count').textContent = data.pending_orders.length;
                })
                .catch(err => console.error('Refresh error:', err));
        }
        function toggleBot() {
            fetch('/api/toggle', {method: 'POST'})
                .then(() => setTimeout(() => location.reload(), 500));
        }
        setInterval(refreshData, 5000);
        window.onload = refreshData;
    </script>
</head>
<body>
    <div class="container">
        {% if not credentials_ok %}
        <div class="warning">
            ⚠️ <strong>API credentials not configured!</strong> Set KRAKEN_API_KEY, KRAKEN_API_SECRET
        </div>
        {% endif %}
        
        <div class="header">
            <h1>🚀 Kraken Margin Bot</h1>
            <div class="header-right">
                <span class="status {{ 'status-active' if bot_active else 'status-inactive' }}">
                    {{ 'ACTIVE' if bot_active else 'STOPPED' }}
                </span>
                <span style="margin-left: 6px; font-size: 10px; opacity: 0.8;">{{ leverage }}x</span>
            </div>
        </div>
        
        <!-- Strategy Info Box -->
        <div class="strategy-box">
            <div class="strategy-card">
                <h3><span class="dot dot-blue"></span> Mean Reversion <span style="color:#3b82f6;">(ADX &lt; 25)</span></h3>
                <ul>
                    <li><span class="label">Long:</span> Price ≤ Lower BB, RSI &lt; 40</li>
                    <li><span class="label">Short:</span> Price ≥ Upper BB, RSI &gt; 60</li>
                    <li><span class="label">TP:</span> Middle BB | <span class="label">SL:</span> 1.5× ATR</li>
                </ul>
            </div>
            <div class="strategy-card">
                <h3><span class="dot dot-orange"></span> Trend Following <span style="color:#f59e0b;">(ADX ≥ 25)</span></h3>
                <ul>
                    <li><span class="label">Long:</span> Price &gt; EMA50, MACD+, RSI 45-70</li>
                    <li><span class="label">Short:</span> Price &lt; EMA50, MACD-, RSI 30-55</li>
                    <li><span class="label">TP:</span> 2× ATR | <span class="label">SL:</span> 1× ATR</li>
                </ul>
            </div>
        </div>
        
        <div class="stats">
            <div class="stat-card">
                <div class="stat-label">Balance</div>
                <div class="stat-value" id="balance">${{ "%.2f"|format(balance) }}</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">P&L</div>
                <div class="stat-value {{ 'positive' if total_pnl >= 0 else 'negative' }}" id="pnl">
                    ${{ "%+.2f"|format(total_pnl) }}
                </div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Positions</div>
                <div class="stat-value"><span id="positions-count">{{ positions|length }}</span>/{{ max_pos }}</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Pending</div>
                <div class="stat-value" id="pending-count">{{ pending|length }}</div>
            </div>
            <div class="stat-card">
                <div class="stat-label">Trades</div>
                <div class="stat-value">{{ trades|length }}</div>
            </div>
        </div>
        
        <div class="section" style="padding: 8px 12px;">
            <button class="btn {{ 'btn-danger' if bot_active else 'btn-success' }}" onclick="toggleBot()">
                {{ 'STOP BOT' if bot_active else 'START BOT' }}
            </button>
        </div>
        
        {% if pending %}
        <div class="section">
            <div class="section-title">⏳ Pending Orders</div>
            {% for o in pending %}
            <div class="position">
                <span class="badge badge-pending">PENDING</span>
                <span class="badge {{ 'badge-long' if o.action == 'LONG' else 'badge-short' }}">{{ o.action }}</span>
                <strong style="margin-left: 6px; font-size: 12px;">{{ o.pair }}</strong>
                <div class="text-muted mt-1">{{ o.time[:16] }}</div>
            </div>
            {% endfor %}
        </div>
        {% endif %}
        
        <div class="section">
            <div class="section-title">📊 Open Positions</div>
            {% if positions %}
                {% for p in positions %}
                <div class="position">
                    <div class="flex-between">
                        <div>
                            <span class="badge {{ 'badge-long' if p.action == 'LONG' else 'badge-short' }}">{{ p.action }}</span>
                            <span class="badge {{ 'badge-mr' if p.strategy == 'MEAN_REVERSION' else 'badge-tf' }}">{{ 'MR' if p.strategy == 'MEAN_REVERSION' else 'TF' }}</span>
                            <strong style="margin-left: 6px; font-size: 12px;">{{ p.pair }}</strong>
                        </div>
                        <div class="text-right">
                            <div class="{{ 'positive' if p.pnl >= 0 else 'negative' }}" style="font-weight: 600; font-size: 13px;">
                                ${{ "%+.2f"|format(p.pnl) }}
                            </div>
                            <div class="text-muted {{ 'positive' if p.pnl_pct >= 0 else 'negative' }}">
                                {{ "%+.2f"|format(p.pnl_pct) }}%
                            </div>
                        </div>
                    </div>
                    <div class="text-muted mt-1">
                        Entry: ${{ "%.4f"|format(p.entry_price) }} | Held: {{ p.candles }} candles
                    </div>
                </div>
                {% endfor %}
            {% else %}
                <p class="text-muted">No open positions</p>
            {% endif %}
        </div>
        
        <div class="section">
            <div class="section-title">📈 Market Summary</div>
            <table>
                <tr>
                    <th>Pair</th>
                    <th class="text-right">Price</th>
                    <th class="text-right">RSI</th>
                    <th class="text-right">ADX</th>
                    <th style="text-align:center;">Mode</th>
                    <th style="text-align:center;">Signal</th>
                </tr>
                {% for m in markets %}
                <tr>
                    <td><strong>{{ m.pair }}</strong></td>
                    <td class="text-right">${{ m.price }}</td>
                    <td class="text-right" style="color:{{ '#ef4444' if m.rsi > 70 else '#10b981' if m.rsi < 30 else '#888' }}">{{ "%.0f"|format(m.rsi) }}</td>
                    <td class="text-right">{{ "%.0f"|format(m.adx) }}</td>
                    <td style="text-align:center;">
                        <span class="badge {{ 'badge-mr' if m.adx < 25 else 'badge-tf' }}">{{ 'MR' if m.adx < 25 else 'TF' }}</span>
                    </td>
                    <td style="text-align:center;">
                        {% if m.signal %}
                        <span class="badge {{ 'badge-long' if m.signal == 'LONG' else 'badge-short' }}">{{ m.signal }}</span>
                        {% else %}-{% endif %}
                    </td>
                </tr>
                {% endfor %}
            </table>
        </div>
        
        <div class="section">
            <div class="section-title">📜 Recent Trades</div>
            {% if trades %}
                {% for t in trades[:8] %}
                <div class="trade">
                    <div class="flex-between">
                        <div>
                            <span class="badge {{ 'badge-long' if t.action == 'LONG' else 'badge-short' }}">{{ t.action }}</span>
                            <strong style="margin-left: 6px; font-size: 11px;">{{ t.pair }}</strong>
                        </div>
                        <div class="text-right">
                            <span class="{{ 'positive' if t.pnl > 0 else 'negative' }}" style="font-weight: 600;">
                                ${{ "%+.2f"|format(t.pnl) }}
                            </span>
                            <span class="text-muted {{ 'positive' if t.pnl_percent > 0 else 'negative' }}">
                                ({{ "%+.1f"|format(t.pnl_percent) }}%)
                            </span>
                        </div>
                    </div>
                    <div class="text-muted mt-1">{{ t.reason }}</div>
                </div>
                {% endfor %}
            {% else %}
                <p class="text-muted">No trades yet</p>
            {% endif %}
        </div>
        
        <div style="font-size: 9px; color: #444; text-align: center; padding: 8px;">
            {{ pairs|join(' • ') }} | {{ timeframe }}m | {{ pos_size }}% size | Last: {{ last_check or 'Never' }}
        </div>
    </div>
</body>
</html>
"""


@app.route('/')
def dashboard():
    """Render main dashboard"""
    # Get market data for each pair
    markets = []
    for pair in CONFIG['PAIRS']:
        try:
            candles = get_ohlc_data(pair, CONFIG['TIMEFRAME'])
            if candles and len(candles) >= 100:
                closes = [float(c[4]) for c in candles]
                price = closes[-1]
                rsi = calculate_rsi_wilder(closes, CONFIG['RSI_PERIOD'])
                adx = calculate_adx(candles, CONFIG['ADX_PERIOD'])
                signal = analyze_signal(pair)
                markets.append({
                    'pair': pair,
                    'price': f"{price:.4f}",
                    'rsi': rsi,
                    'adx': adx,
                    'signal': signal['action'] if signal else None
                })
        except Exception as e:
            logger.debug(f"Error getting market data for {pair}: {e}")
    
    # Calculate unrealized P&L for positions
    positions = []
    for pos in state.get_positions():
        current_price = get_ticker_price(pos['pair'])
        pnl = 0
        pnl_pct = 0
        candles = calculate_candles_held(pos['entry_time'])
        
        if current_price:
            if pos['action'] == 'LONG':
                pnl_pct = ((current_price - pos['entry_price']) / pos['entry_price']) * 100 * CONFIG['LEVERAGE']
            else:
                pnl_pct = ((pos['entry_price'] - current_price) / pos['entry_price']) * 100 * CONFIG['LEVERAGE']
            pnl = (pos['volume'] * pos['entry_price']) * (pnl_pct / 100)
        
        positions.append({
            **pos,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'candles': candles
        })
    
    credentials_ok = bool(CONFIG['API_KEY'] and CONFIG['API_SECRET'])
    
    return render_template_string(
        HTML_TEMPLATE,
        credentials_ok=credentials_ok,
        bot_active=state.get('bot_active'),
        balance=state.get('balance', 0),
        total_pnl=state.get('total_pnl', 0),
        positions=positions,
        pending=state.get_pending_orders(),
        trades=state.get('trades', []),
        markets=markets,
        last_check=state.get('last_check'),
        max_pos=CONFIG['MAX_POSITIONS'],
        leverage=CONFIG['LEVERAGE'],
        timeframe=CONFIG['TIMEFRAME'],
        pairs=CONFIG['PAIRS'],
        pos_size=CONFIG['POSITION_SIZE_PERCENT'],
        stop_bal=CONFIG['ACCOUNT_STOP_BALANCE'],
        bb_p=CONFIG['BB_PERIOD'],
        bb_s=CONFIG['BB_STD'],
        rsi_p=CONFIG['RSI_PERIOD'],
        rsi_lo=CONFIG['RSI_OVERSOLD'],
        rsi_hi=CONFIG['RSI_OVERBOUGHT'],
        adx_t=CONFIG['ADX_THRESHOLD']
    )


@app.route('/api/status')
def api_status():
    """Return current state as JSON"""
    return jsonify(state.get_all())


@app.route('/api/toggle', methods=['POST'])
def api_toggle():
    """Toggle bot on/off"""
    # Import here to avoid circular import
    from main import start_trading_loop
    
    current = state.get('bot_active')
    state.set('bot_active', not current)
    
    if not current:
        start_trading_loop()
        logger.info("Bot started via dashboard")
    else:
        logger.info("Bot stopped via dashboard")
    
    return jsonify({'active': state.get('bot_active')})


def start_dashboard():
    """Start Flask dashboard in background thread"""
    thread = threading.Thread(
        target=lambda: app.run(host='0.0.0.0', port=5000, debug=False, use_reloader=False),
        daemon=True,
        name="Dashboard"
    )
    thread.start()
    logger.info("Dashboard started at http://localhost:5000")
