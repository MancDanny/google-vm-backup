#!/bin/bash
# KrakenAI — Fix fees + Paper mode (combined)
# Run: bash ~/fix_and_paper.sh

set -e
cd ~/kraken-trader/backend

echo "=== KrakenAI Fix & Paper Setup ==="

# ── 1. Restore kraken_executor.py from most recent backup ──
LATEST_BACKUP=$(ls -td ~/kraken-trader/backups/*/ 2>/dev/null | head -1)
if [ -n "$LATEST_BACKUP" ] && [ -f "${LATEST_BACKUP}kraken_executor.py" ]; then
    cp "${LATEST_BACKUP}kraken_executor.py" kraken_executor.py
    echo "✓ Restored kraken_executor.py from $LATEST_BACKUP"
else
    echo "⚠ No backup found, working with current file"
fi

# ── 2. New backup ──
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR=~/kraken-trader/backups/$TIMESTAMP
mkdir -p "$BACKUP_DIR"
cp config.py kraken_executor.py main.py "$BACKUP_DIR/"
echo "✓ Backed up to $BACKUP_DIR"

# ── 3. Apply ALL fixes to kraken_executor.py in one pass ──
python3 << 'PYEOF'
import ast

PATH = "kraken_executor.py"
with open(PATH) as f:
    content = f.read()

changes = []

# ── FIX A: Remove conditional close from place_order ──
if 'close[ordertype]' in content:
    # Remove the stop loss conditional close block
    old = '''        # Add stop loss as close order
        if stop_loss:
            data["close[ordertype]"] = "stop-loss"
            data["close[price]"] = str(round(stop_loss, 2))'''
    content = content.replace(old, '')
    
    # Also remove stop_loss parameter from place_order signature
    content = content.replace(
        '''    def place_order(self, pair: str, direction: str, order_type: str,
                    volume: float, price: float = None,
                    leverage: int = None,
                    stop_loss: float = None,
                    take_profit: float = None) -> Optional[str]:''',
        '''    def place_order(self, pair: str, direction: str, order_type: str,
                    volume: float, price: float = None,
                    leverage: int = None) -> Optional[str]:'''
    )
    changes.append("Removed conditional close from place_order")

# ── FIX B: Remove stop_loss= from place_short call to place_order ──
if 'stop_loss=stop_loss,' in content:
    content = content.replace(
        '''            stop_loss=stop_loss,
''', '')
    changes.append("Removed stop_loss param from place_short->place_order")

# ── FIX C: Fix leverage in close_position ──
if "int(float(pos.get(\"leverage\", 1)))" in content:
    content = content.replace(
        'leverage = int(float(pos.get("leverage", 1)))',
        'leverage = db_pos.get("leverage", 10)  # Use DB leverage'
    )
    changes.append("Fixed leverage in close_position")

# ── FIX D: Add _place_sl_and_tp if missing ──
if '_place_sl_and_tp' not in content:
    sl_tp_method = '''
    def _place_sl_and_tp(self, pair: str, direction: str, volume: float,
                         stop_loss: float, take_profit: float,
                         leverage: int = 1):
        """Place SL and TP as two separate orders after entry fills."""
        if direction == "short":
            close_direction = "buy"
        else:
            close_direction = "sell"

        if stop_loss > 0:
            sl_id = self.place_order(
                pair=pair,
                direction=close_direction,
                order_type="stop-loss",
                volume=volume,
                price=stop_loss,
                leverage=leverage if leverage > 1 else None,
            )
            if sl_id:
                logger.info(f"SL {close_direction} placed: {sl_id} at ${stop_loss}")
            else:
                logger.error(f"FAILED to place SL at ${stop_loss}!")

        if take_profit > 0:
            tp_id = self.place_order(
                pair=pair,
                direction=close_direction,
                order_type="limit",
                volume=volume,
                price=take_profit,
                leverage=leverage if leverage > 1 else None,
            )
            if tp_id:
                logger.info(f"TP {close_direction} placed: {tp_id} at ${take_profit}")
            else:
                logger.error(f"FAILED to place TP at ${take_profit}!")

'''
    # Insert before place_short
    content = content.replace(
        '    def place_short(self',
        sl_tp_method + '    def place_short(self'
    )
    changes.append("Added _place_sl_and_tp method")

# ── FIX E: Add _cancel_pair_orders if missing ──
if '_cancel_pair_orders' not in content:
    cancel_method = '''
    def _cancel_pair_orders(self, pair: str):
        """Cancel all open orders for a specific pair."""
        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))
        open_orders = self.get_open_orders()
        cancelled = 0
        for order in open_orders:
            order_pair = order.get("descr", {}).get("pair", "")
            if kraken_pair.replace("Z", "").replace("X", "") in order_pair or order_pair in kraken_pair:
                self.cancel_order(order["id"])
                cancelled += 1
        if cancelled:
            logger.info(f"Cancelled {cancelled} remaining orders for {pair}")

'''
    content = content.replace(
        '    def _place_sl_and_tp(self',
        cancel_method + '    def _place_sl_and_tp(self'
    )
    changes.append("Added _cancel_pair_orders method")

# ── FIX F: Fix fee tracking — find "fees=0" and fix properly ──
# We need to add fee calculation BEFORE the log_trade call, not inside it
lines = content.split('\n')
new_lines = []
i = 0
while i < len(lines):
    line = lines[i]
    if 'fees=0,' in line and 'log_trade' not in line:
        # This is a fees=0 line inside a log_trade call
        indent = len(line) - len(line.lstrip())
        # Replace with fees=fees
        new_lines.append(line.replace('fees=0,', 'fees=fees,'))
        i += 1
        continue
    elif 'self.db.log_trade(' in line.strip():
        # Found a log_trade call — check if next few lines have fees=0
        has_fees_zero = False
        for j in range(i+1, min(i+8, len(lines))):
            if 'fees=0' in lines[j]:
                has_fees_zero = True
                break
        
        if has_fees_zero:
            # Insert fee calc before this line
            indent = len(line) - len(line.lstrip())
            spaces = ' ' * indent
            new_lines.append(f'{spaces}notional = size * lev')
            new_lines.append(f'{spaces}fees = round(notional * 0.0052, 2)  # 0.26% per side')
            new_lines.append(f'{spaces}pnl = round(pnl - fees, 2)')
            new_lines.append(line)
            i += 1
            continue
    
    new_lines.append(line)
    i += 1

content = '\n'.join(new_lines)

# Now replace any remaining fees=0 with fees=fees
content = content.replace('fees=0,', 'fees=fees,')

# Also replace pnl=round(pnl, 2) with pnl=pnl in log_trade calls
# (since we now compute pnl before the call)
lines = content.split('\n')
new_lines2 = []
in_log_trade = False
for line in lines:
    if 'self.db.log_trade(' in line:
        in_log_trade = True
    if in_log_trade and 'pnl=round(pnl, 2)' in line:
        line = line.replace('pnl=round(pnl, 2)', 'pnl=pnl')
    if in_log_trade and ')' in line and 'close_reason' in line:
        in_log_trade = False
    new_lines2.append(line)

content = '\n'.join(new_lines2)
changes.append("Fixed fee tracking (calculated before log_trade)")

# ── FIX G: Add stop-loss order type support to place_order ──
if "stop-loss" not in content or 'order_type == "stop-loss"' not in content:
    old_limit = '''        if order_type == "limit" and price:
            data["price"] = str(round(price, 2))'''
    new_limit = '''        if order_type == "limit" and price:
            data["price"] = str(round(price, 2))

        if order_type == "stop-loss" and price:
            data["price"] = str(round(price, 2))'''
    if old_limit in content and 'stop-loss' not in content.split(old_limit)[1][:100]:
        content = content.replace(old_limit, new_limit)
        changes.append("Added stop-loss order type to place_order")

# ── FIX H: Block longs under 0.85 confidence in execute_decision ──
if 'Long blocked' not in content:
    old_exec = '''        if action == "place_long":'''
    # Find the first occurrence that's NOT inside an if/elif chain
    idx = content.find(old_exec)
    if idx > 0:
        # Check if next line is about confidence
        next_lines = content[idx+len(old_exec):idx+len(old_exec)+200]
        if 'confidence' not in next_lines:
            new_exec = '''        if action == "place_long":
            confidence = decision.get("confidence", 0)
            if confidence < 0.85:
                logger.info(f"Long blocked: confidence {confidence} < 0.85 threshold. Shorts preferred.")
                return True

        if action == "place_long":'''
            content = content.replace(old_exec, new_exec, 1)
            changes.append("Added long blocking under 0.85 confidence")

# ── SYNTAX CHECK ──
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

with open(PATH, 'w') as f:
    f.write(content)

for c in changes:
    print(f"  ✓ {c}")

PYEOF

# ── 4. Add PAPER_TRADING to config.py ──
if grep -q "PAPER_TRADING" config.py; then
    sed -i 's/PAPER_TRADING = False/PAPER_TRADING = True/' config.py
else
    python3 -c "
content = open('config.py').read()
lines = content.split('\n')
insert_idx = 0
for i, line in enumerate(lines):
    if line.startswith('import ') or line.startswith('from '):
        insert_idx = i + 1
lines.insert(insert_idx, '')
lines.insert(insert_idx + 1, '# Paper trading mode — simulates orders, no real money')
lines.insert(insert_idx + 2, 'PAPER_TRADING = True')
lines.insert(insert_idx + 3, '')
open('config.py', 'w').write('\n'.join(lines))
print('✓ PAPER_TRADING = True added to config.py')
"
fi

# ── 5. Paper trading wrapper in kraken_executor.py ──
python3 << 'PYEOF'
import ast

content = open('kraken_executor.py').read()

if 'PAPER_TRADING' in content:
    print("✓ Paper trading already patched")
else:
    # Add import
    import_block = "\ntry:\n    from config import PAPER_TRADING\nexcept ImportError:\n    PAPER_TRADING = False\n"
    lines = content.split('\n')
    insert_idx = 0
    for i, line in enumerate(lines):
        if line.startswith('import ') or line.startswith('from '):
            insert_idx = i + 1
    lines.insert(insert_idx, import_block)
    content = '\n'.join(lines)

    # Wrap place_order — add paper sim at start of method body
    # Find the first line of place_order body (the docstring or first statement)
    old_body = '        """\n        Place a clean order on Kraken. No conditional closes attached.'
    if old_body not in content:
        # Try original docstring
        old_body = '        """\n        Place an order on Kraken.'
    
    if old_body in content:
        paper_block = '''        # Paper trading — simulate without hitting Kraken
        if PAPER_TRADING:
            import uuid
            fake_id = "PAPER-" + uuid.uuid4().hex[:12].upper()
            logger.info(f"[PAPER] {direction} {order_type} {volume:.6f} {pair} @ ${price} lev={leverage} -> {fake_id}")
            return fake_id

        """'''
        content = content.replace(old_body, paper_block + old_body.lstrip().lstrip('"'), 1)
        print("✓ place_order: paper simulation added")
    else:
        # Fallback: find place_order and add after first line of body
        idx = content.find('    def place_order(self')
        if idx >= 0:
            # Find the docstring end
            doc_start = content.find('"""', idx)
            doc_end = content.find('"""', doc_start + 3)
            if doc_end > 0:
                insert_point = doc_end + 3
                # Skip to next newline
                nl = content.find('\n', insert_point)
                paper_code = '''
        # Paper trading — simulate without hitting Kraken
        if PAPER_TRADING:
            import uuid
            fake_id = "PAPER-" + uuid.uuid4().hex[:12].upper()
            logger.info(f"[PAPER] Simulated: {direction} {order_type} {volume} {pair} @ ${price} -> {fake_id}")
            return fake_id
'''
                content = content[:nl+1] + paper_code + content[nl+1:]
                print("✓ place_order: paper simulation added (fallback)")

    # Paper auto-fill in sync
    old_sync = '        if pos_status == "pending" and kraken_order_id:'
    paper_sync = '''        if pos_status == "pending" and kraken_order_id:
            # Paper: auto-fill on next cycle
            if PAPER_TRADING and kraken_order_id.startswith("PAPER-"):
                self.db.update_position_status(pos_id, "open")
                logger.info(f"[PAPER] {pair} order auto-filled")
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
                return {"action": "filled", "details": f"[PAPER] {pair} filled, SL ${sl} + TP ${tp}"}

'''
    if old_sync in content:
        content = content.replace(old_sync, paper_sync, 1)
        print("✓ sync: paper auto-fill added")

    # Paper position monitoring (check price vs SL/TP)
    old_open = '        if pos_status == "open":'
    paper_open = '''        if pos_status == "open":
            # Paper: check live price against SL/TP
            if PAPER_TRADING:
                ticker = self.get_ticker(pair)
                if ticker:
                    price_now = ticker["last"]
                    entry = db_pos["entry_price"]
                    sl = db_pos.get("stop_loss", 0)
                    tp = db_pos.get("take_profit", 0)
                    lev = db_pos.get("leverage", 1)
                    size = db_pos.get("size_usd", 0)
                    hit_sl = hit_tp = False
                    if direction == "short":
                        hit_sl = sl and price_now >= sl
                        hit_tp = tp and price_now <= tp
                    else:
                        hit_sl = sl and price_now <= sl
                        hit_tp = tp and price_now >= tp
                    if hit_sl or hit_tp:
                        reason = "take_profit_hit" if hit_tp else "stop_loss_triggered"
                        close_price = tp if hit_tp else sl
                        if direction == "short":
                            pnl = (entry - close_price) / entry * size * lev if entry else 0
                        else:
                            pnl = (close_price - entry) / entry * size * lev if entry else 0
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
                        logger.warning(f"[PAPER] {pair} {direction} {reason}! ${close_price:.2f} PnL: ${pnl:.2f}")
                        return {"action": reason, "details": f"[PAPER] {pair} {reason} PnL: ${pnl:.2f}"}
                    return {"action": "none", "details": f"[PAPER] {pair} active (${price_now:.2f} SL:${sl} TP:${tp})"}

'''
    if old_open in content:
        content = content.replace(old_open, paper_open, 1)
        print("✓ sync: paper SL/TP monitoring added")

    # Paper balance
    old_bal = '    def get_usd_balance(self'
    if old_bal in content:
        paper_bal = '''    def _get_paper_balance(self):
        """Get simulated paper balance."""
        import sqlite3
        try:
            conn = sqlite3.connect('trading_data.db')
            row = conn.execute("SELECT value FROM paper_balance WHERE id=1").fetchone()
            conn.close()
            return float(row[0]) if row else 100.0
        except:
            return 100.0

    def get_usd_balance(self'''
        content = content.replace(old_bal, paper_bal, 1)
        
        # Add paper check in get_usd_balance body
        old_doc = '        """Get available USD balance."""'
        if old_doc in content:
            content = content.replace(
                old_doc,
                old_doc + '\n        if PAPER_TRADING:\n            return self._get_paper_balance()',
                1
            )
        print("✓ Paper balance method added")

    # Syntax check
    try:
        ast.parse(content)
        print("✓ Final syntax check passed")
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

PYEOF

# ── 6. Initialize paper balance ──
python3 -c "
import sqlite3
conn = sqlite3.connect('trading_data.db')
conn.execute('CREATE TABLE IF NOT EXISTS paper_balance (id INTEGER PRIMARY KEY, value REAL)')
conn.execute('INSERT OR REPLACE INTO paper_balance (id, value) VALUES (1, 100.0)')
conn.commit()
conn.close()
print('✓ Paper balance initialized at \$100.00')
"

# ── 7. Create trade log viewer ──
cat > ~/trade_log.sh << 'VIEWER'
#!/bin/bash
cd ~/kraken-trader/backend
python3 -c "
import sqlite3

conn = sqlite3.connect('trading_data.db')

try:
    paper = conn.execute('SELECT value FROM paper_balance WHERE id=1').fetchone()
    mode = 'PAPER' if paper else 'LIVE'
    bal = paper[0] if paper else 0
except:
    mode = 'LIVE'
    bal = 0

print()
print('=' * 70)
print(f'  KrakenAI Trader | {mode} MODE | Balance: \${bal:.2f}')
print('=' * 70)

pos = conn.execute(\"\"\"SELECT pair, direction, entry_price, stop_loss, take_profit,
    leverage, size_usd, status, opened_at FROM positions
    WHERE status IN ('open','pending') ORDER BY opened_at DESC LIMIT 1\"\"\").fetchone()

if pos:
    p, d, e, sl, tp, lv, sz, st, oa = pos
    icon = 'SHORT' if d == 'short' else 'LONG'
    print(f'  OPEN: {p} {icon} ({st}) | Entry: \${e:.2f} | SL: \${sl:.2f} | TP: \${tp:.2f} | {lv}x | \${sz:.2f}')
else:
    print('  No open position')

print('-' * 70)
print(f\"  {'Time':<14} {'Pair':<10} {'Dir':<6} {'Entry':>8} {'Close':>8} {'PnL':>8} {'Fees':>6} {'Reason':<18} {'Dur'}\")
print('-' * 70)

trades = conn.execute(\"\"\"SELECT pair, direction, entry_price, close_price, pnl, fees,
    close_reason, duration_minutes, opened_at FROM trades ORDER BY opened_at DESC LIMIT 15\"\"\").fetchall()

tw = tl = tp_sum = tf = 0
for t in trades:
    p, d, e, c, pnl, fees, r, dur, oa = t
    fees = fees or 0
    pnl = pnl or 0
    tp_sum += pnl
    tf += fees
    if pnl > 0: tw += 1
    elif pnl < 0: tl += 1
    ds = f'{dur:.0f}m' if dur and dur < 60 else f'{dur/60:.1f}h' if dur else '?'
    icon = '+' if pnl > 0 else ' ' if pnl == 0 else ''
    time_str = oa[5:16].replace('T',' ') if oa else '?'
    print(f'  {time_str:<14} {p:<10} {d:<6} \${e:>7.2f} \${c:>7.2f} {icon}\${pnl:>7.2f} \${fees:>5.2f} {(r or \"?\")[:18]:<18} {ds}')

print('-' * 70)
n = len(trades)
wr = f'{(tw/n*100):.0f}%' if n else '0%'
print(f'  {n} trades | {tw}W {tl}L | WR: {wr} | PnL: \${tp_sum:+.2f} | Fees: \${tf:.2f}')
print('=' * 70)
print()

conn.close()
"
VIEWER
chmod +x ~/trade_log.sh
echo "✓ Trade log viewer: bash ~/trade_log.sh"

# ── 8. Restart ──
sudo systemctl restart kraken-trader
sleep 3

if sudo systemctl is-active --quiet kraken-trader; then
    echo ""
    echo "═══════════════════════════════════════════════════"
    echo "  ✓ Bot running in PAPER TRADING mode"
    echo "  Paper balance: \$100.00"
    echo "  Real money: SAFE"
    echo ""
    echo "  View trades:  bash ~/trade_log.sh"
    echo "  View logs:    sudo journalctl -u kraken-trader -f"
    echo "  Go live:      Edit config.py → PAPER_TRADING = False"
    echo "═══════════════════════════════════════════════════"
else
    echo "✗ Bot failed to start!"
    sudo journalctl -u kraken-trader -n 20 --no-pager
    echo ""
    echo "Rolling back..."
    cp "$BACKUP_DIR/kraken_executor.py" kraken_executor.py
    cp "$BACKUP_DIR/config.py" config.py
    cp "$BACKUP_DIR/main.py" main.py
    sudo systemctl restart kraken-trader
fi
