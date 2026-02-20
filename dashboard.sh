#!/bin/bash
# KrakenAI Trader — Web Dashboard
# Adds a live trade dashboard to the existing Flask server on port 8080
# Run: bash ~/dashboard.sh

set -e
cd ~/kraken-trader/backend

echo "=== Installing KrakenAI Dashboard ==="

# ── 1. Create the dashboard HTML ──
cat > dashboard.html << 'HTMLEOF'
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>KrakenAI Trader</title>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@300;400;500;600;700&family=Outfit:wght@300;400;500;600;700&display=swap" rel="stylesheet">
<style>
:root {
    --bg: #0a0a0f;
    --surface: #12121a;
    --surface2: #1a1a26;
    --border: #2a2a3a;
    --text: #e0e0e8;
    --text-dim: #7a7a8e;
    --green: #00e676;
    --green-dim: rgba(0,230,118,0.1);
    --red: #ff5252;
    --red-dim: rgba(255,82,82,0.1);
    --blue: #448aff;
    --blue-dim: rgba(68,138,255,0.1);
    --yellow: #ffd740;
    --yellow-dim: rgba(255,215,64,0.1);
}

* { margin: 0; padding: 0; box-sizing: border-box; }

body {
    background: var(--bg);
    color: var(--text);
    font-family: 'Outfit', sans-serif;
    min-height: 100vh;
    overflow-x: hidden;
}

.noise {
    position: fixed;
    top: 0; left: 0; right: 0; bottom: 0;
    background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 256 256' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='4' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='0.03'/%3E%3C/svg%3E");
    pointer-events: none;
    z-index: 0;
}

.container {
    max-width: 1100px;
    margin: 0 auto;
    padding: 24px 20px;
    position: relative;
    z-index: 1;
}

/* Header */
.header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 32px;
    padding-bottom: 20px;
    border-bottom: 1px solid var(--border);
}

.logo {
    display: flex;
    align-items: center;
    gap: 12px;
}

.logo-icon {
    width: 36px;
    height: 36px;
    background: linear-gradient(135deg, var(--blue), var(--green));
    border-radius: 8px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 18px;
}

.logo h1 {
    font-family: 'JetBrains Mono', monospace;
    font-size: 20px;
    font-weight: 600;
    letter-spacing: -0.5px;
}

.logo h1 span { color: var(--text-dim); font-weight: 300; }

.status-badge {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 14px;
    border-radius: 20px;
    font-size: 13px;
    font-weight: 500;
    font-family: 'JetBrains Mono', monospace;
}

.status-badge.paper {
    background: var(--yellow-dim);
    color: var(--yellow);
    border: 1px solid rgba(255,215,64,0.2);
}

.status-badge.live {
    background: var(--red-dim);
    color: var(--red);
    border: 1px solid rgba(255,82,82,0.2);
}

.status-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    animation: pulse 2s infinite;
}

.paper .status-dot { background: var(--yellow); }
.live .status-dot { background: var(--red); }

@keyframes pulse {
    0%, 100% { opacity: 1; }
    50% { opacity: 0.4; }
}

/* Stats Grid */
.stats {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
    gap: 12px;
    margin-bottom: 28px;
}

.stat {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px;
}

.stat-label {
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 1.2px;
    color: var(--text-dim);
    margin-bottom: 6px;
}

.stat-value {
    font-family: 'JetBrains Mono', monospace;
    font-size: 22px;
    font-weight: 600;
}

.stat-value.positive { color: var(--green); }
.stat-value.negative { color: var(--red); }

/* Position Card */
.section-title {
    font-size: 13px;
    text-transform: uppercase;
    letter-spacing: 1.5px;
    color: var(--text-dim);
    margin-bottom: 12px;
    font-weight: 500;
}

.position-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
    margin-bottom: 28px;
}

.position-card.short { border-left: 3px solid var(--red); }
.position-card.long { border-left: 3px solid var(--green); }
.position-card.empty { border-left: 3px solid var(--border); }

.pos-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 14px;
}

.pos-pair {
    font-family: 'JetBrains Mono', monospace;
    font-size: 18px;
    font-weight: 600;
}

.pos-dir {
    padding: 4px 10px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 600;
    font-family: 'JetBrains Mono', monospace;
    text-transform: uppercase;
}

.pos-dir.short { background: var(--red-dim); color: var(--red); }
.pos-dir.long { background: var(--green-dim); color: var(--green); }
.pos-dir.pending { background: var(--yellow-dim); color: var(--yellow); }

.pos-details {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
    gap: 12px;
}

.pos-detail-label {
    font-size: 11px;
    color: var(--text-dim);
    text-transform: uppercase;
    letter-spacing: 0.8px;
}

.pos-detail-value {
    font-family: 'JetBrains Mono', monospace;
    font-size: 15px;
    margin-top: 2px;
}

.empty-state {
    color: var(--text-dim);
    font-size: 14px;
    text-align: center;
    padding: 12px;
}

/* Trade Table */
.trades-wrap {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
    margin-bottom: 28px;
}

.trades-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
}

.trades-table th {
    background: var(--surface2);
    padding: 12px 14px;
    text-align: left;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 1px;
    color: var(--text-dim);
    font-weight: 500;
    border-bottom: 1px solid var(--border);
}

.trades-table td {
    padding: 11px 14px;
    border-bottom: 1px solid rgba(42,42,58,0.5);
    font-family: 'JetBrains Mono', monospace;
    font-size: 12.5px;
}

.trades-table tr:last-child td { border-bottom: none; }

.trades-table tr:hover { background: rgba(255,255,255,0.02); }

.pnl-positive { color: var(--green); }
.pnl-negative { color: var(--red); }
.pnl-zero { color: var(--text-dim); }

.dir-tag {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 600;
}

.dir-tag.short { background: var(--red-dim); color: var(--red); }
.dir-tag.long { background: var(--green-dim); color: var(--green); }

.reason-tag {
    font-size: 11px;
    color: var(--text-dim);
}

/* Daily PnL */
.daily-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 10px;
    margin-bottom: 28px;
}

.daily-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px;
    text-align: center;
}

.daily-date {
    font-size: 12px;
    color: var(--text-dim);
    margin-bottom: 6px;
}

.daily-pnl {
    font-family: 'JetBrains Mono', monospace;
    font-size: 18px;
    font-weight: 600;
}

.daily-trades {
    font-size: 11px;
    color: var(--text-dim);
    margin-top: 4px;
}

/* Footer */
.footer {
    text-align: center;
    color: var(--text-dim);
    font-size: 12px;
    padding-top: 16px;
    border-top: 1px solid var(--border);
}

.refresh-note {
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    color: var(--text-dim);
    margin-bottom: 20px;
    text-align: right;
}

/* Mobile */
@media (max-width: 600px) {
    .container { padding: 16px 12px; }
    .header { flex-direction: column; gap: 12px; align-items: flex-start; }
    .stats { grid-template-columns: repeat(2, 1fr); }
    .trades-table { font-size: 11px; }
    .trades-table th, .trades-table td { padding: 8px 6px; }
    .pos-details { grid-template-columns: repeat(2, 1fr); }
}
</style>
</head>
<body>
<div class="noise"></div>
<div class="container">
    <div class="header">
        <div class="logo">
            <div class="logo-icon">⚡</div>
            <h1>KrakenAI <span>Trader</span></h1>
        </div>
        <div id="status-badge" class="status-badge paper">
            <div class="status-dot"></div>
            <span id="mode-text">PAPER</span>
        </div>
    </div>

    <div class="stats" id="stats-grid"></div>

    <div class="section-title">Current Position</div>
    <div id="position-card"></div>

    <div class="section-title">Recent Trades</div>
    <div class="trades-wrap">
        <table class="trades-table">
            <thead>
                <tr>
                    <th>Time</th>
                    <th>Pair</th>
                    <th>Dir</th>
                    <th>Entry</th>
                    <th>Close</th>
                    <th>PnL</th>
                    <th>Fees</th>
                    <th>Reason</th>
                    <th>Dur</th>
                </tr>
            </thead>
            <tbody id="trades-body"></tbody>
        </table>
    </div>

    <div class="section-title">Daily Performance</div>
    <div class="daily-grid" id="daily-grid"></div>

    <div class="refresh-note" id="refresh-note">Auto-refreshes every 30s</div>

    <div class="footer">
        KrakenAI Trader Dashboard — Data from trading_data.db
    </div>
</div>

<script>
async function fetchData() {
    try {
        const res = await fetch('/api/dashboard');
        return await res.json();
    } catch(e) {
        console.error('Fetch failed:', e);
        return null;
    }
}

function pnlClass(val) {
    if (val > 0) return 'pnl-positive';
    if (val < 0) return 'pnl-negative';
    return 'pnl-zero';
}

function formatDuration(mins) {
    if (!mins) return '—';
    if (mins >= 60) return (mins/60).toFixed(1) + 'h';
    return Math.round(mins) + 'm';
}

function formatTime(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    return d.toLocaleDateString('en-GB', {day:'2-digit',month:'short'}) + ' ' +
           d.toLocaleTimeString('en-GB', {hour:'2-digit',minute:'2-digit'});
}

function formatReason(r) {
    if (!r) return '—';
    return r.replace(/_/g, ' ').replace(/triggered|hit/g, '').trim();
}

function render(data) {
    if (!data) return;

    // Mode
    const badge = document.getElementById('status-badge');
    const modeText = document.getElementById('mode-text');
    if (data.paper_mode) {
        badge.className = 'status-badge paper';
        modeText.textContent = 'PAPER';
    } else {
        badge.className = 'status-badge live';
        modeText.textContent = 'LIVE';
    }

    // Stats
    const totalPnl = data.trades.reduce((s,t) => s + (t.pnl||0), 0);
    const totalFees = data.trades.reduce((s,t) => s + (t.fees||0), 0);
    const wins = data.trades.filter(t => t.pnl > 0).length;
    const losses = data.trades.filter(t => t.pnl < 0).length;
    const total = data.trades.length;
    const winRate = total > 0 ? ((wins/total)*100).toFixed(0) : '0';

    document.getElementById('stats-grid').innerHTML = `
        <div class="stat">
            <div class="stat-label">Balance</div>
            <div class="stat-value">$${data.balance.toFixed(2)}</div>
        </div>
        <div class="stat">
            <div class="stat-label">Total PnL</div>
            <div class="stat-value ${pnlClass(totalPnl)}">${totalPnl >= 0 ? '+' : ''}$${totalPnl.toFixed(2)}</div>
        </div>
        <div class="stat">
            <div class="stat-label">Total Fees</div>
            <div class="stat-value">$${totalFees.toFixed(2)}</div>
        </div>
        <div class="stat">
            <div class="stat-label">Win Rate</div>
            <div class="stat-value">${winRate}%</div>
        </div>
        <div class="stat">
            <div class="stat-label">Trades</div>
            <div class="stat-value">${wins}W / ${losses}L</div>
        </div>
    `;

    // Position
    const pos = data.position;
    const pc = document.getElementById('position-card');
    if (pos) {
        const dirClass = pos.direction;
        const statusClass = pos.status === 'pending' ? 'pending' : pos.direction;
        pc.innerHTML = `
            <div class="position-card ${dirClass}">
                <div class="pos-header">
                    <span class="pos-pair">${pos.pair}</span>
                    <span class="pos-dir ${statusClass}">${pos.status === 'pending' ? 'PENDING' : pos.direction.toUpperCase()}</span>
                </div>
                <div class="pos-details">
                    <div><div class="pos-detail-label">Entry</div><div class="pos-detail-value">$${pos.entry_price.toFixed(2)}</div></div>
                    <div><div class="pos-detail-label">Stop Loss</div><div class="pos-detail-value">$${pos.stop_loss.toFixed(2)}</div></div>
                    <div><div class="pos-detail-label">Take Profit</div><div class="pos-detail-value">$${pos.take_profit.toFixed(2)}</div></div>
                    <div><div class="pos-detail-label">Leverage</div><div class="pos-detail-value">${pos.leverage}x</div></div>
                    <div><div class="pos-detail-label">Size</div><div class="pos-detail-value">$${pos.size_usd.toFixed(2)}</div></div>
                    <div><div class="pos-detail-label">Opened</div><div class="pos-detail-value">${formatTime(pos.opened_at)}</div></div>
                </div>
            </div>
        `;
    } else {
        pc.innerHTML = `<div class="position-card empty"><div class="empty-state">No open position — waiting for signal</div></div>`;
    }

    // Trades
    const tbody = document.getElementById('trades-body');
    tbody.innerHTML = data.trades.map(t => `
        <tr>
            <td>${formatTime(t.opened_at)}</td>
            <td>${t.pair}</td>
            <td><span class="dir-tag ${t.direction}">${t.direction.toUpperCase()}</span></td>
            <td>$${t.entry_price.toFixed(2)}</td>
            <td>$${t.close_price.toFixed(2)}</td>
            <td class="${pnlClass(t.pnl)}">${t.pnl >= 0 ? '+' : ''}$${t.pnl.toFixed(2)}</td>
            <td>$${(t.fees||0).toFixed(2)}</td>
            <td><span class="reason-tag">${formatReason(t.close_reason)}</span></td>
            <td>${formatDuration(t.duration_minutes)}</td>
        </tr>
    `).join('');

    // Daily
    const dg = document.getElementById('daily-grid');
    dg.innerHTML = data.daily.map(d => `
        <div class="daily-card">
            <div class="daily-date">${d.date}</div>
            <div class="daily-pnl ${pnlClass(d.total_pnl)}">${d.total_pnl >= 0 ? '+' : ''}$${d.total_pnl.toFixed(2)}</div>
            <div class="daily-trades">${d.trades_count} trades · ${d.wins}W/${d.losses}L</div>
        </div>
    `).join('');

    document.getElementById('refresh-note').textContent =
        `Last updated: ${new Date().toLocaleTimeString('en-GB')} · Auto-refreshes every 30s`;
}

async function update() {
    const data = await fetchData();
    render(data);
}

update();
setInterval(update, 30000);
</script>
</body>
</html>
HTMLEOF

echo "✓ Dashboard HTML created"

# ── 2. Add API route and dashboard route to main.py ──
python3 << 'PYEOF'
import ast

content = open('main.py').read()

if '/api/dashboard' in content:
    print("✓ Dashboard routes already exist (skipping)")
else:
    # Find where Flask routes are defined and add new ones
    dashboard_routes = '''
    @app.route('/dashboard')
    def dashboard_page():
        """Serve the trading dashboard."""
        try:
            with open('dashboard.html', 'r') as f:
                return f.read(), 200, {'Content-Type': 'text/html'}
        except FileNotFoundError:
            return "Dashboard not found", 404

    @app.route('/api/dashboard')
    def dashboard_data():
        """JSON API for dashboard data."""
        import sqlite3
        import json

        try:
            from config import PAPER_TRADING
        except ImportError:
            PAPER_TRADING = False

        conn = sqlite3.connect('trading_data.db')
        conn.row_factory = sqlite3.Row

        # Balance
        balance = 0
        if PAPER_TRADING:
            try:
                row = conn.execute("SELECT value FROM paper_balance WHERE id=1").fetchone()
                balance = float(row[0]) if row else 100.0
            except:
                balance = 100.0
        else:
            try:
                balance = self.executor.get_usd_balance()
            except:
                balance = 0

        # Open position
        pos_row = conn.execute("""
            SELECT pair, direction, entry_price, stop_loss, take_profit,
                   leverage, size_usd, status, opened_at, kraken_order_id
            FROM positions WHERE status IN ('open', 'pending')
            ORDER BY opened_at DESC LIMIT 1
        """).fetchone()

        position = None
        if pos_row:
            position = dict(pos_row)

        # Recent trades
        trade_rows = conn.execute("""
            SELECT pair, direction, entry_price, close_price, pnl, fees,
                   close_reason, duration_minutes, opened_at, closed_at, leverage, size_usd
            FROM trades ORDER BY opened_at DESC LIMIT 20
        """).fetchall()
        trades = [dict(r) for r in trade_rows]

        # Daily PnL
        daily_rows = conn.execute("""
            SELECT date, total_pnl, trades_count, wins, losses
            FROM daily_pnl ORDER BY date DESC LIMIT 7
        """).fetchall()
        daily = [dict(r) for r in daily_rows]

        conn.close()

        return json.dumps({
            'paper_mode': PAPER_TRADING,
            'balance': balance,
            'position': position,
            'trades': trades,
            'daily': daily,
        }), 200, {'Content-Type': 'application/json'}

'''

    # Find a good place to insert — after the last @app.route block
    # Look for the pattern where Flask routes end
    insert_marker = None
    
    # Try to find existing route definitions
    if '@app.route' in content:
        # Find the last @app.route and its function, insert after
        lines = content.split('\n')
        last_route_end = 0
        in_route = False
        route_indent = 0
        
        for i, line in enumerate(lines):
            if '@app.route' in line:
                in_route = True
                route_indent = len(line) - len(line.lstrip())
            elif in_route and line.strip() and not line.strip().startswith('@') and not line.strip().startswith('def '):
                # Inside route function body
                pass
            elif in_route and (line.strip().startswith('@') or line.strip().startswith('def ') or (line.strip() and len(line) - len(line.lstrip()) <= route_indent and 'def ' not in lines[i-1] if i > 0 else False)):
                last_route_end = i
                in_route = False
        
        if last_route_end == 0:
            last_route_end = len(lines) - 1
            for i in range(len(lines)-1, 0, -1):
                if lines[i].strip().startswith('return') and '@app.route' in '\n'.join(lines[max(0,i-10):i]):
                    last_route_end = i + 1
                    break
        
        # Insert after the last route block
        # Find a blank line after routes to insert
        for i in range(last_route_end, min(last_route_end + 5, len(lines))):
            if not lines[i].strip():
                last_route_end = i + 1
                break
        
        lines.insert(last_route_end, dashboard_routes)
        content = '\n'.join(lines)
    else:
        # No routes found, append before main loop
        content = content.replace(
            'if __name__',
            dashboard_routes + '\nif __name__'
        )

    try:
        ast.parse(content)
        open('main.py', 'w').write(content)
        print("✓ Dashboard routes added to main.py")
    except SyntaxError as e:
        print(f"✗ Syntax error at line {e.lineno}: {e.msg}")
        err_lines = content.splitlines()
        start = max(0, e.lineno - 5)
        end = min(len(err_lines), e.lineno + 5)
        for i in range(start, end):
            marker = ">>>" if i == e.lineno - 1 else "   "
            print(f"  {marker} {i+1}: {err_lines[i]}")
        exit(1)

PYEOF

# ── 3. Fix the balance fetch for live mode (use Kraken API directly) ──
python3 << 'PYEOF'
content = open('main.py').read()

# Replace the balance fetch in dashboard API to work without self reference
content = content.replace(
    '''            try:
                balance = self.executor.get_usd_balance()
            except:
                balance = 0''',
    '''            try:
                import sys
                sys.path.insert(0, '.')
                from kraken_executor import KrakenExecutor
                from database import Database as DB2
                _db = DB2()
                _ex = KrakenExecutor(_db)
                balance = _ex.get_usd_balance()
            except:
                balance = 0'''
)

open('main.py', 'w').write(content)

import ast
ast.parse(open('main.py').read())
print("✓ Balance fetch fixed for live mode")
PYEOF

# ── 4. Restart ──
sudo systemctl restart kraken-trader
sleep 3

if sudo systemctl is-active --quiet kraken-trader; then
    echo ""
    echo "✓ Dashboard installed!"
    echo ""
    echo "═══════════════════════════════════════════════════"
    echo "  📊 Dashboard: http://34.30.142.173:8080/dashboard"
    echo "  📡 API:       http://34.30.142.173:8080/api/dashboard"
    echo "  🔄 Auto-refreshes every 30 seconds"
    echo "═══════════════════════════════════════════════════"
else
    echo "✗ Bot failed to start!"
    echo "Check: sudo journalctl -u kraken-trader -n 30 --no-pager"
fi
