#!/bin/bash
# KrakenAI — Apply remaining fixes + paper mode
# Does NOT restore from backup — works on current file
# Run: bash ~/final_patch.sh

set -e
cd ~/kraken-trader/backend

echo "=== KrakenAI Final Patch ==="

# ── 1. Fix kraken_executor.py ──
python3 << 'PYEOF'
import ast

content = open('kraken_executor.py').read()
changes = []

# ── A: Add _place_sl_and_tp if missing ──
if '_place_sl_and_tp' not in content:
    method = '''
    def _place_sl_and_tp(self, pair, direction, volume, stop_loss, take_profit, leverage=1):
        """Place SL and TP as two separate orders after entry fills."""
        close_dir = "buy" if direction == "short" else "sell"
        if stop_loss > 0:
            sl_id = self.place_order(pair=pair, direction=close_dir, order_type="stop-loss",
                                     volume=volume, price=stop_loss,
                                     leverage=leverage if leverage > 1 else None)
            if sl_id:
                logger.info(f"SL {close_dir} placed: {sl_id} at ${stop_loss}")
            else:
                logger.error(f"FAILED to place SL at ${stop_loss}!")
        if take_profit > 0:
            tp_id = self.place_order(pair=pair, direction=close_dir, order_type="limit",
                                     volume=volume, price=take_profit,
                                     leverage=leverage if leverage > 1 else None)
            if tp_id:
                logger.info(f"TP {close_dir} placed: {tp_id} at ${take_profit}")
            else:
                logger.error(f"FAILED to place TP at ${take_profit}!")

'''
    content = content.replace('    def place_short(self', method + '    def place_short(self')
    changes.append("Added _place_sl_and_tp")

# ── B: Add _cancel_pair_orders if missing ──
if '_cancel_pair_orders' not in content:
    method = '''
    def _cancel_pair_orders(self, pair):
        """Cancel all open orders for a specific pair."""
        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))
        for order in self.get_open_orders():
            op = order.get("descr", {}).get("pair", "")
            if kraken_pair.replace("Z","").replace("X","") in op or op in kraken_pair:
                self.cancel_order(order["id"])
                logger.info(f"Cancelled order {order['id']} for {pair}")

'''
    content = content.replace('    def _place_sl_and_tp(', method + '    def _place_sl_and_tp(')
    changes.append("Added _cancel_pair_orders")

# ── C: Add stop-loss order type support ──
if 'order_type == "stop-loss"' not in content:
    old = '''        if order_type == "limit" and price:
            data["price"] = str(round(price, 2))'''
    new = '''        if order_type == "limit" and price:
            data["price"] = str(round(price, 2))
        if order_type == "stop-loss" and price:
            data["price"] = str(round(price, 2))'''
    content = content.replace(old, new, 1)
    changes.append("Added stop-loss order type support")

# ── D: Fix leverage in close_position ──
if 'int(float(pos.get("leverage", 1)))' in content:
    content = content.replace(
        'leverage = int(float(pos.get("leverage", 1)))',
        'leverage = db_pos.get("leverage", 10)')
    changes.append("Fixed leverage in close_position")

# ── E: Fix fee tracking — put calc BEFORE log_trade, not inside ──
lines = content.split('\n')
new_lines = []
i = 0
while i < len(lines):
    line = lines[i]
    # Look for self.db.log_trade( and check if fees=0 is nearby
    if 'self.db.log_trade(' in line.strip():
        # Scan ahead for fees=0
        has_fees_zero = False
        for j in range(i+1, min(i+8, len(lines))):
            if 'fees=0' in lines[j]:
                has_fees_zero = True
                break
        if has_fees_zero:
            indent = len(line) - len(line.lstrip())
            sp = ' ' * indent
            new_lines.append(sp + 'notional = size * lev\n')
            new_lines.append(sp + 'fees = round(notional * 0.0052, 2)\n')
            new_lines.append(sp + 'pnl = round(pnl - fees, 2)\n')
            new_lines.append(line)
            i += 1
            continue
    # Replace fees=0 with fees=fees
    if 'fees=0,' in line:
        line = line.replace('fees=0,', 'fees=fees,')
    # Replace pnl=round(pnl, 2) with pnl=pnl (only in log_trade context)
    if 'pnl=round(pnl, 2),' in line and 'log_trade' not in line:
        line = line.replace('pnl=round(pnl, 2),', 'pnl=pnl,')
    new_lines.append(line)
    i += 1
content = '\n'.join(new_lines)
changes.append("Fixed fee tracking")

# ── F: Block longs under 0.85 confidence ──
if 'Long blocked' not in content:
    old = '        if action == "place_long":'
    idx = content.find(old)
    if idx >= 0:
        block = '''        if action == "place_long":
            conf = decision.get("confidence", 0)
            if conf < 0.85:
                logger.info(f"Long blocked: confidence {conf} < 0.85")
                return True

        if action == "place_long":'''
        content = content[:idx] + block + content[idx+len(old):]
        changes.append("Longs blocked under 0.85 confidence")

# ── SYNTAX CHECK ──
try:
    ast.parse(content)
except SyntaxError as e:
    el = content.splitlines()
    print(f"SYNTAX ERROR line {e.lineno}: {e.msg}")
    for j in range(max(0,e.lineno-4), min(len(el),e.lineno+4)):
        m = ">>>" if j == e.lineno-1 else "   "
        print(f"  {m} {j+1}: {el[j]}")
    exit(1)

open('kraken_executor.py', 'w').write(content)
print("✓ kraken_executor.py syntax OK")
for c in changes:
    print(f"  ✓ {c}")
PYEOF

# ── 2. Add PAPER_TRADING to config ──
if grep -q "PAPER_TRADING" config.py; then
    sed -i 's/PAPER_TRADING = False/PAPER_TRADING = True/' config.py
    echo "✓ Paper trading enabled"
else
    sed -i '1s/^/PAPER_TRADING = True  # Set False for live trading\n/' config.py
    echo "✓ PAPER_TRADING = True added"
fi

# ── 3. Add paper trading to kraken_executor ──
python3 << 'PYEOF'
import ast
content = open('kraken_executor.py').read()

if 'PAPER_TRADING' in content:
    print("✓ Paper trading already in executor")
else:
    # Add import at very top after existing imports
    lines = content.split('\n')
    last_import = 0
    for i, l in enumerate(lines):
        if l.startswith('import ') or l.startswith('from '):
            last_import = i
    lines.insert(last_import + 1, '')
    lines.insert(last_import + 2, 'try:')
    lines.insert(last_import + 3, '    from config import PAPER_TRADING')
    lines.insert(last_import + 4, 'except ImportError:')
    lines.insert(last_import + 5, '    PAPER_TRADING = False')
    content = '\n'.join(lines)

    # Add paper sim to place_order (after docstring)
    marker = '        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))'
    paper = '''        if PAPER_TRADING:
            import uuid
            fid = "PAPER-" + uuid.uuid4().hex[:12].upper()
            logger.info(f"[PAPER] {direction} {order_type} {volume:.6f} {pair} @ ${price} lev={leverage} -> {fid}")
            return fid
'''
    content = content.replace(marker, paper + '        ' + marker.strip(), 1)

    # Paper auto-fill in sync
    old = '        if pos_status == "pending" and kraken_order_id:'
    new = '''        if pos_status == "pending" and kraken_order_id:
            if PAPER_TRADING and str(kraken_order_id).startswith("PAPER-"):
                self.db.update_position_status(pos_id, "open")
                tp = db_pos.get("take_profit", 0)
                sl = db_pos.get("stop_loss", 0)
                entry_price = db_pos.get("entry_price", 0)
                size = db_pos.get("size_usd", 0)
                lev = db_pos.get("leverage", 1)
                vol = (size * lev) / entry_price if direction == "short" and entry_price else size / entry_price if entry_price else 0
                logger.info(f"[PAPER] {pair} filled. SL ${sl} TP ${tp} simulated")
                return {"action": "filled", "details": f"[PAPER] {pair} filled"}
'''
    content = content.replace(old, new, 1)

    # Paper SL/TP check for open positions
    old2 = '        if pos_status == "open":'
    new2 = '''        if pos_status == "open":
            if PAPER_TRADING:
                ticker = self.get_ticker(pair)
                if ticker:
                    px = ticker["last"]
                    entry = db_pos["entry_price"]
                    sl = db_pos.get("stop_loss", 0)
                    tp = db_pos.get("take_profit", 0)
                    lev = db_pos.get("leverage", 1)
                    size = db_pos.get("size_usd", 0)
                    hit_sl = (sl and px >= sl) if direction == "short" else (sl and px <= sl)
                    hit_tp = (tp and px <= tp) if direction == "short" else (tp and px >= tp)
                    if hit_sl or hit_tp:
                        reason = "take_profit_hit" if hit_tp else "stop_loss_triggered"
                        cp = tp if hit_tp else sl
                        pnl = ((entry - cp) / entry * size * lev) if direction == "short" else ((cp - entry) / entry * size * lev) if entry else 0
                        notional = size * lev
                        fees = round(notional * 0.0052, 2)
                        pnl = round(pnl - fees, 2)
                        self.db.close_position(pos_id, cp, pnl, reason)
                        from datetime import datetime as dtc, timezone
                        oa = db_pos["opened_at"]
                        ca = dtc.now(timezone.utc).isoformat()
                        dur = (dtc.fromisoformat(ca) - dtc.fromisoformat(oa)).total_seconds() / 60
                        self.db.log_trade(pair=pair, direction=direction, entry_price=entry,
                            close_price=cp, leverage=lev, size_usd=size, pnl=pnl, fees=fees,
                            opened_at=oa, closed_at=ca, duration_minutes=round(dur, 1), close_reason=reason)
                        self.db.update_daily_pnl(pnl, pnl > 0)
                        logger.warning(f"[PAPER] {pair} {direction} {reason}! ${cp:.2f} PnL: ${pnl:.2f}")
                        return {"action": reason, "details": f"[PAPER] PnL: ${pnl:.2f}"}
                    return {"action": "none", "details": f"[PAPER] {pair} open (${px:.2f} SL:{sl} TP:{tp})"}
'''
    content = content.replace(old2, new2, 1)

    # Paper balance
    old3 = '    def get_usd_balance(self'
    new3 = '''    def _get_paper_balance(self):
        import sqlite3
        try:
            conn = sqlite3.connect('trading_data.db')
            r = conn.execute("SELECT value FROM paper_balance WHERE id=1").fetchone()
            conn.close()
            return float(r[0]) if r else 100.0
        except:
            return 100.0

    def get_usd_balance(self'''
    content = content.replace(old3, new3, 1)

    old4 = '        """Get available USD balance."""'
    content = content.replace(old4,
        old4 + '\n        if PAPER_TRADING:\n            return self._get_paper_balance()', 1)

    try:
        ast.parse(content)
        open('kraken_executor.py', 'w').write(content)
        print("✓ Paper trading patched into executor")
    except SyntaxError as e:
        el = content.splitlines()
        print(f"SYNTAX ERROR line {e.lineno}: {e.msg}")
        for j in range(max(0,e.lineno-4), min(len(el),e.lineno+4)):
            m = ">>>" if j==e.lineno-1 else "   "
            print(f"  {m} {j+1}: {el[j]}")
        exit(1)
PYEOF

# ── 4. Init paper balance ──
python3 -c "
import sqlite3
conn = sqlite3.connect('trading_data.db')
conn.execute('CREATE TABLE IF NOT EXISTS paper_balance (id INTEGER PRIMARY KEY, value REAL)')
conn.execute('INSERT OR REPLACE INTO paper_balance (id, value) VALUES (1, 100.0)')
conn.commit()
conn.close()
print('✓ Paper balance: \$100.00')
"

# ── 5. Clean backup ──
mkdir -p ~/kraken-trader/backups/clean
cp kraken_executor.py config.py ~/kraken-trader/backups/clean/
echo "✓ Clean backup saved"

# ── 6. Trade log viewer ──
cat > ~/trade_log.sh << 'VIEWER'
#!/bin/bash
cd ~/kraken-trader/backend
python3 -c "
import sqlite3
conn = sqlite3.connect('trading_data.db')
try:
    paper = conn.execute('SELECT value FROM paper_balance WHERE id=1').fetchone()
    mode = 'PAPER'; bal = paper[0] if paper else 100
except:
    mode = 'LIVE'; bal = 0
print()
print('=' * 70)
print(f'  KrakenAI | {mode} | Balance: \${bal:.2f}')
print('=' * 70)
pos = conn.execute(\"\"\"SELECT pair,direction,entry_price,stop_loss,take_profit,leverage,size_usd,status,opened_at FROM positions WHERE status IN ('open','pending') ORDER BY opened_at DESC LIMIT 1\"\"\").fetchone()
if pos:
    p,d,e,sl,tp,lv,sz,st,oa = pos
    print(f'  OPEN: {p} {d.upper()} ({st}) Entry:\${e:.2f} SL:\${sl:.2f} TP:\${tp:.2f} {lv}x \${sz:.2f}')
else:
    print('  No open position')
print('-' * 70)
print(f\"  {'Time':<14} {'Pair':<10} {'Dir':<6} {'Entry':>8} {'Close':>8} {'PnL':>8} {'Fees':>6} {'Reason':<18} {'Dur'}\")
print('-' * 70)
trades = conn.execute(\"\"\"SELECT pair,direction,entry_price,close_price,pnl,fees,close_reason,duration_minutes,opened_at FROM trades ORDER BY opened_at DESC LIMIT 15\"\"\").fetchall()
tw=tl=tp_sum=tf=0
for t in trades:
    p,d,e,c,pnl,fees,r,dur,oa = t
    fees=fees or 0; pnl=pnl or 0; tp_sum+=pnl; tf+=fees
    if pnl>0: tw+=1
    elif pnl<0: tl+=1
    ds=f'{dur:.0f}m' if dur and dur<60 else f'{dur/60:.1f}h' if dur else '?'
    ts=oa[5:16].replace('T',' ') if oa else '?'
    print(f'  {ts:<14} {p:<10} {d:<6} \${e:>7.2f} \${c:>7.2f} \${pnl:>+7.2f} \${fees:>5.2f} {(r or \"?\")[:18]:<18} {ds}')
n=len(trades)
print('-' * 70)
wr=f'{(tw/n*100):.0f}%' if n else '0%'
print(f'  {n} trades | {tw}W {tl}L | WR: {wr} | PnL: \${tp_sum:+.2f} | Fees: \${tf:.2f}')
print('=' * 70)
conn.close()
"
VIEWER
chmod +x ~/trade_log.sh
echo "✓ Trade viewer: bash ~/trade_log.sh"

# ── 7. Restart ──
sudo systemctl restart kraken-trader
sleep 3
if sudo systemctl is-active --quiet kraken-trader; then
    echo ""
    echo "═══════════════════════════════════════════"
    echo "  ✓ PAPER TRADING MODE ACTIVE"
    echo "  Balance: \$100 (simulated)"
    echo "  Real money: SAFE"
    echo "  Trades: bash ~/trade_log.sh"
    echo "  Logs: sudo journalctl -u kraken-trader -f"
    echo "  Live: edit config.py PAPER_TRADING = False"
    echo "═══════════════════════════════════════════"
else
    echo "✗ Failed to start"
    sudo journalctl -u kraken-trader -n 20 --no-pager
fi
