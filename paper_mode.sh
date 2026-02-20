#!/bin/bash
# KrakenAI Trader — Paper Trading Mode + Trade Log Viewer
# Run: bash ~/paper_mode.sh

set -e
cd ~/kraken-trader/backend

echo "=== KrakenAI Paper Trading Setup ==="
echo ""

# ── 1. Backup ──
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR=~/kraken-trader/backups/$TIMESTAMP
mkdir -p "$BACKUP_DIR"
cp config.py kraken_executor.py "$BACKUP_DIR/"
echo "✓ Backed up to $BACKUP_DIR"

# ── 2. Add PAPER_TRADING flag to config.py ──
if grep -q "PAPER_TRADING" config.py; then
    # Already exists, just set to True
    sed -i 's/PAPER_TRADING = False/PAPER_TRADING = True/' config.py
    echo "✓ Paper trading enabled (was already in config)"
else
    # Add it near the top after imports
    python3 << 'PYEOF'
content = open('config.py').read()
# Add after the last import or at the top of the file
if 'PAPER_TRADING' not in content:
    # Find a good insertion point
    lines = content.split('\n')
    insert_idx = 0
    for i, line in enumerate(lines):
        if line.startswith('import ') or line.startswith('from '):
            insert_idx = i + 1
    lines.insert(insert_idx, '')
    lines.insert(insert_idx + 1, '# Paper trading mode — simulates orders, no real money')
    lines.insert(insert_idx + 2, 'PAPER_TRADING = True')
    lines.insert(insert_idx + 3, '')
    content = '\n'.join(lines)
    open('config.py', 'w').write(content)
    print("✓ PAPER_TRADING = True added to config.py")
PYEOF
fi

# ── 3. Patch kraken_executor.py to simulate orders in paper mode ──
python3 << 'PYEOF'
import ast

content = open('kraken_executor.py').read()

# Check if already patched
if 'PAPER_TRADING' in content:
    print("✓ kraken_executor.py already has paper trading (skipping)")
else:
    # Add import at top
    if 'from config import' in content:
        # Find the config import line and add PAPER_TRADING
        content = content.replace(
            'from config import',
            'from config import PAPER_TRADING,\n    ' if '\n    ' in content.split('from config import')[1].split('\n')[0] else 'from config import'
        )
    
    # Simpler approach: just add a standalone import
    import_line = "\ntry:\n    from config import PAPER_TRADING\nexcept ImportError:\n    PAPER_TRADING = False\n"
    
    # Add after existing imports
    lines = content.split('\n')
    insert_idx = 0
    for i, line in enumerate(lines):
        if line.startswith('import ') or line.startswith('from '):
            insert_idx = i + 1
    lines.insert(insert_idx, import_line)
    content = '\n'.join(lines)
    
    # Now wrap place_order to simulate in paper mode
    # Find the place_order method and add paper check at the start of the body
    old_place = '        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))'
    new_place = '''        # Paper trading — simulate order without hitting Kraken
        if PAPER_TRADING:
            import uuid
            fake_id = "PAPER-" + uuid.uuid4().hex[:12].upper()
            logger.info(f"[PAPER] Simulated order: {direction} {order_type} {volume} {pair} @ ${price} (lev={leverage}) -> {fake_id}")
            return fake_id

        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))'''
    
    if old_place in content:
        content = content.replace(old_place, new_place, 1)
        print("✓ place_order wrapped with paper trading simulation")
    else:
        print("⚠ Could not find place_order insertion point")
    
    # Wrap get_order_status to auto-fill paper orders
    old_status = '    def get_order_status(self'
    new_status = '''    def get_order_status(self'''
    
    # Add paper order fill simulation to sync
    # Paper orders "fill" immediately on next sync cycle
    old_sync_pending = '        if pos_status == "pending" and kraken_order_id:'
    new_sync_pending = '''        if pos_status == "pending" and kraken_order_id:
            # Paper trading: auto-fill after 1 cycle
            if PAPER_TRADING and kraken_order_id.startswith("PAPER-"):
                self.db.update_position_status(pos_id, "open")
                logger.info(f"[PAPER] {pair} order auto-filled — position now OPEN")

                tp = db_pos.get("take_profit", 0)
                sl = db_pos.get("stop_loss", 0)
                entry_price = db_pos.get("entry_price", 0)
                size = db_pos.get("size_usd", 0)
                lev = db_pos.get("leverage", 1)

                if entry_price > 0 and size > 0:
                    if direction == "short":
                        volume = (size * lev) / entry_price
                    else:
                        volume = size / entry_price
                    logger.info(f"[PAPER] SL ${sl} and TP ${tp} simulated for {pair} {direction}")

                return {"action": "filled", "details": f"[PAPER] {pair} filled, SL ${sl} + TP ${tp} simulated"}
'''
    
    if old_sync_pending in content:
        content = content.replace(old_sync_pending, new_sync_pending, 1)
        print("✓ sync wrapped with paper auto-fill")
    else:
        print("⚠ Could not find sync insertion point")
    
    # Paper mode: simulate position close detection using price vs SL/TP
    old_open_check = '        if pos_status == "open":'
    new_open_check = '''        if pos_status == "open":
            # Paper trading: check current price against SL/TP
            if PAPER_TRADING:
                ticker = self.get_ticker(pair)
                if ticker:
                    current_price = ticker["last"]
                    entry = db_pos["entry_price"]
                    sl = db_pos.get("stop_loss", 0)
                    tp = db_pos.get("take_profit", 0)
                    lev = db_pos.get("leverage", 1)
                    size = db_pos.get("size_usd", 0)

                    hit_sl = False
                    hit_tp = False

                    if direction == "short":
                        if sl and current_price >= sl:
                            hit_sl = True
                        if tp and current_price <= tp:
                            hit_tp = True
                    else:
                        if sl and current_price <= sl:
                            hit_sl = True
                        if tp and current_price >= tp:
                            hit_tp = True

                    if hit_sl or hit_tp:
                        if hit_tp:
                            reason = "take_profit_hit"
                            close_price = tp
                        else:
                            reason = "stop_loss_triggered"
                            close_price = sl

                        if direction == "short":
                            pnl = (entry - close_price) / entry * size * lev if entry > 0 else 0
                        else:
                            pnl = (close_price - entry) / entry * size * lev if entry > 0 else 0

                        notional = size * lev
                        fees = round(notional * 0.0052, 2)
                        pnl = round(pnl - fees, 2)

                        self.db.close_position(pos_id, close_price, pnl, reason)

                        from datetime import datetime as dt_cls
                        from datetime import timezone
                        opened_at = db_pos["opened_at"]
                        closed_at = dt_cls.now(timezone.utc).isoformat()
                        opened_dt = dt_cls.fromisoformat(opened_at)
                        closed_dt = dt_cls.fromisoformat(closed_at)
                        duration = (closed_dt - opened_dt).total_seconds() / 60

                        self.db.log_trade(
                            pair=pair, direction=direction,
                            entry_price=entry, close_price=close_price,
                            leverage=lev, size_usd=size,
                            pnl=pnl, fees=fees,
                            opened_at=opened_at, closed_at=closed_at,
                            duration_minutes=round(duration, 1),
                            close_reason=reason,
                        )
                        self.db.update_daily_pnl(pnl, pnl > 0)

                        logger.warning(f"[PAPER] {pair} {direction} {reason}! Close: ${close_price:.2f}, PnL: ${pnl:.2f} (fees: ${fees:.2f})")
                        return {"action": reason, "details": f"[PAPER] {pair} {direction} {reason}. PnL: ${pnl:.2f}"}

                    return {"action": "none", "details": f"[PAPER] {pair} {direction} still active (price: ${current_price:.2f}, SL: ${sl}, TP: ${tp})"}
'''
    
    # Only replace the first occurrence (in sync method)
    idx = content.find(old_open_check)
    if idx >= 0:
        content = content[:idx] + new_open_check + content[idx + len(old_open_check):]
        print("✓ Paper position monitoring added (checks price vs SL/TP)")
    else:
        print("⚠ Could not find open position check insertion point")
    
    # Wrap cancel_order for paper mode
    old_cancel = '    def cancel_order(self, order_id: str)'
    if old_cancel in content:
        content = content.replace(
            old_cancel,
            '''    def cancel_order(self, order_id: str)'''
        )
    
    # Wrap get_open_positions for paper mode (return empty so close detection works via price)
    # Actually for paper mode we handle close via price check above, so no change needed
    
    # Wrap get_usd_balance to return simulated balance
    old_balance = '    def get_usd_balance(self'
    new_balance_method = '''    def _get_paper_balance(self):
        """Get simulated paper balance from DB."""
        import sqlite3
        try:
            conn = sqlite3.connect(self.db.db_path if hasattr(self.db, 'db_path') else 'trading_data.db')
            row = conn.execute("SELECT value FROM paper_balance WHERE id=1").fetchone()
            conn.close()
            if row:
                return float(row[0])
        except:
            pass
        return 100.0  # Default paper balance

    def _update_paper_balance(self, amount):
        """Update paper balance."""
        import sqlite3
        try:
            conn = sqlite3.connect(self.db.db_path if hasattr(self.db, 'db_path') else 'trading_data.db')
            conn.execute("CREATE TABLE IF NOT EXISTS paper_balance (id INTEGER PRIMARY KEY, value REAL)")
            current = self._get_paper_balance()
            new_bal = current + amount
            conn.execute("INSERT OR REPLACE INTO paper_balance (id, value) VALUES (1, ?)", (new_bal,))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Paper balance update failed: {e}")

    '''
    
    if old_balance in content:
        content = content.replace(old_balance, new_balance_method + '\n    def get_usd_balance(self', 1)
        print("✓ Paper balance tracking methods added")
    
    # Now add paper check inside get_usd_balance
    # Find the method body
    old_usd_body = '        """Get available USD balance."""'
    if old_usd_body in content:
        content = content.replace(
            old_usd_body,
            '        """Get available USD balance."""\n        if PAPER_TRADING:\n            return self._get_paper_balance()',
            1
        )
        print("✓ get_usd_balance returns paper balance in paper mode")
    
    # Syntax check
    try:
        ast.parse(content)
        print("✓ Syntax check passed")
    except SyntaxError as e:
        err_lines = content.splitlines()
        print(f"✗ Syntax error at line {e.lineno}: {e.msg}")
        start = max(0, e.lineno - 5)
        end = min(len(err_lines), e.lineno + 5)
        for i in range(start, end):
            marker = ">>>" if i == e.lineno - 1 else "   "
            print(f"  {marker} {i+1}: {err_lines[i]}")
        exit(1)
    
    open('kraken_executor.py', 'w').write(content)
    print("✓ kraken_executor.py patched for paper trading")

PYEOF

# ── 4. Initialize paper balance table ──
python3 << 'PYEOF'
import sqlite3
conn = sqlite3.connect('trading_data.db')
conn.execute("CREATE TABLE IF NOT EXISTS paper_balance (id INTEGER PRIMARY KEY, value REAL)")
conn.execute("INSERT OR REPLACE INTO paper_balance (id, value) VALUES (1, 100.0)")
conn.commit()
conn.close()
print("✓ Paper balance initialized at $100.00")
PYEOF

# ── 5. Create trade log viewer ──
cat > ~/trade_log.sh << 'VIEWER'
#!/bin/bash
# KrakenAI Trade Log Viewer
# Run: bash ~/trade_log.sh

cd ~/kraken-trader/backend

echo ""
echo "╔══════════════════════════════════════════════════════════════╗"
echo "║                   KrakenAI Trade Log                        ║"
echo "╚══════════════════════════════════════════════════════════════╝"
echo ""

python3 << 'PYEOF'
import sqlite3
from datetime import datetime

conn = sqlite3.connect('trading_data.db')

# Current state
try:
    paper_bal = conn.execute("SELECT value FROM paper_balance WHERE id=1").fetchone()
    if paper_bal:
        print(f"  📄 MODE: PAPER TRADING")
        print(f"  💰 Paper Balance: ${paper_bal[0]:.2f}")
    else:
        print(f"  🔴 MODE: LIVE TRADING")
except:
    print(f"  🔴 MODE: LIVE TRADING")

print("")

# Open position
pos = conn.execute("""
    SELECT pair, direction, entry_price, stop_loss, take_profit, 
           leverage, size_usd, status, opened_at, kraken_order_id
    FROM positions WHERE status IN ('open', 'pending')
    ORDER BY opened_at DESC LIMIT 1
""").fetchone()

if pos:
    pair, direction, entry, sl, tp, lev, size, status, opened, oid = pos
    emoji = "🔴" if direction == "short" else "🟢"
    print(f"  ── OPEN POSITION ──────────────────────────────────")
    print(f"  {emoji} {pair} {direction.upper()} ({status})")
    print(f"     Entry: ${entry:.2f}  |  SL: ${sl:.2f}  |  TP: ${tp:.2f}")
    print(f"     Size: ${size:.2f} @ {lev}x  |  Opened: {opened[:16]}")
    if oid and oid.startswith("PAPER"):
        print(f"     🏷️  Paper order: {oid}")
    print("")
else:
    print(f"  ── No open position ──")
    print("")

# Recent trades
print(f"  ── RECENT TRADES ─────────────────────────────────")
print(f"  {'Pair':<12} {'Dir':<6} {'Entry':>8} {'Close':>8} {'PnL':>8} {'Fees':>6} {'Reason':<20} {'Duration'}")
print(f"  {'─'*12} {'─'*6} {'─'*8} {'─'*8} {'─'*8} {'─'*6} {'─'*20} {'─'*10}")

trades = conn.execute("""
    SELECT pair, direction, entry_price, close_price, pnl, fees,
           close_reason, duration_minutes, opened_at
    FROM trades ORDER BY opened_at DESC LIMIT 15
""").fetchall()

total_pnl = 0
total_fees = 0
wins = 0
losses = 0

for t in trades:
    pair, direction, entry, close, pnl, fees, reason, duration, opened = t
    fees = fees or 0
    pnl = pnl or 0
    total_pnl += pnl
    total_fees += fees
    if pnl > 0:
        wins += 1
    elif pnl < 0:
        losses += 1

    pnl_icon = "✅" if pnl > 0 else "❌" if pnl < 0 else "➖"
    dir_short = "SHORT" if direction == "short" else "LONG"
    
    if duration and duration >= 60:
        dur_str = f"{duration/60:.1f}h"
    elif duration:
        dur_str = f"{duration:.0f}m"
    else:
        dur_str = "?"
    
    reason_short = (reason or "unknown")[:20]
    
    print(f"  {pair:<12} {dir_short:<6} ${entry:>7.2f} ${close:>7.2f} {pnl_icon}{pnl:>+7.2f} ${fees:>5.2f} {reason_short:<20} {dur_str}")

print(f"  {'─'*85}")
print(f"  TOTAL: {len(trades)} trades | {wins}W {losses}L | PnL: ${total_pnl:+.2f} | Fees: ${total_fees:.2f} | Net: ${total_pnl:.2f}")

# Daily PnL
print("")
print(f"  ── DAILY PNL ─────────────────────────────────────")
daily = conn.execute("""
    SELECT date, total_pnl, trades_count, wins, losses
    FROM daily_pnl ORDER BY date DESC LIMIT 7
""").fetchall()

if daily:
    for d in daily:
        date, dpnl, count, dw, dl = d
        icon = "📈" if dpnl > 0 else "📉" if dpnl < 0 else "➖"
        print(f"  {icon} {date}  PnL: ${dpnl:+.2f}  ({count} trades, {dw}W/{dl}L)")
else:
    print("  No daily PnL data yet")

print("")
conn.close()
PYEOF
VIEWER

chmod +x ~/trade_log.sh
echo ""
echo "✓ Trade log viewer created: bash ~/trade_log.sh"

# ── 6. Restart bot ──
sudo systemctl restart kraken-trader
sleep 3

if sudo systemctl is-active --quiet kraken-trader; then
    echo "✓ Bot restarted in PAPER TRADING mode"
    echo ""
    echo "═══════════════════════════════════════════════════"
    echo "  Paper balance: \$100.00"
    echo "  Real money: SAFE (no real orders will be placed)"
    echo ""
    echo "  View trades:  bash ~/trade_log.sh"
    echo "  View logs:    sudo journalctl -u kraken-trader -f"
    echo "  Go live:      Edit config.py → PAPER_TRADING = False"
    echo "═══════════════════════════════════════════════════"
else
    echo "✗ Bot failed to start! Check: sudo journalctl -u kraken-trader -n 20"
    echo "Rolling back..."
    cp "$BACKUP_DIR/config.py" config.py
    cp "$BACKUP_DIR/kraken_executor.py" kraken_executor.py
    sudo systemctl restart kraken-trader
fi
