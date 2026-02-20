            return False
        order_info = result.get("result", {}).get(order_id, {})
        status = order_info.get("status", "")
        if status == "closed":
            logger.info(f"Short sell {order_id} filled. Placing TP buy at ${take_profit}")
            db_pos = self.db.get_open_position()
            if db_pos and db_pos.get("status") == "pending":
                self.db.update_position_status(db_pos["id"], "open")
                logger.info(f"Short position marked as OPEN (filled)")
            tp_id = self._place_take_profit(pair, "buy", volume, take_profit)
            return tp_id is not None
        return False

    def place_long"""

content = content.replace(old, new, 1)

with open("kraken_executor.py", "w") as f:
    f.write(content)
print("✅ Patched")
PYEOF

sudo systemctl restart kraken-trader
grep -n "check_and_place_tp" ~/kraken-trader/backend/main.py
bash ~/fix_short_tp.sh
sudo systemctl is-active kraken-trader && echo "✅ Running"
cd ~/kraken-trader/backend && for f in main.py config.py kraken_executor.py claude_brain.py tier1_logic.py database.py telegram_bot.py admin_agent.py error_hook.py indicators.py; do echo "===== $f ====="; cat "$f"; echo -e "\n\n"; done > ~/full_code_dump.txt
ls -la ~/kraken-trader/backend/
cd ~/kraken-trader/backend && for f in main.py config.py kraken_executor.py claude_brain.py tier1_logic.py database.py telegram_bot.py admin_agent.py error_hook.py indicators.py order_manager.py requirements.txt; do echo "===== $f ====="; cat "$f"; echo -e "\n\n"; done > ~/full_code_dump.txt && echo "Done - $(wc -l < ~/full_code_dump.txt) lines"
cd ~/kraken-trader/backend && cat *.py *.txt > ~/full_code_dump.txt && echo "Done"
cat ~/full_code_dump.txt | head -5
bash ~/deploy_patch.sh
cp ~/main_cleaned.py ~/kraken-trader/backend/main.py && python3 -c "import ast; ast.parse(open('$HOME/kraken-trader/backend/main.py').read()); print('Syntax OK')" && sudo systemctl start kraken-trader && sleep 3 && sudo systemctl is-active kraken-trader
cd ~/kraken-trader/backend && python3 -c "
content = open('config.py').read()

# Replace TRADING_PAIRS
old = '''TRADING_PAIRS = [
    \"SOL/USD\",
    \"XRP/USD\",
    \"LINK/USD\",
    \"ADA/USD\",
    \"LTC/USD\",
    \"AVAX/USD\",
    \"ETH/USD\",
]'''

new = '''TRADING_PAIRS = [
    \"SOL/USD\",
    \"ETH/USD\",
    \"AVAX/USD\",
    \"LINK/USD\",
]'''

content = content.replace(old, new)
open('config.py','w').write(content)
print('Done')
" && sudo systemctl restart kraken-trader && sleep 3 && sudo systemctl is-active kraken-trader
cd ~/kraken-trader/backend && python3 -c "
from kraken_executor import KrakenExecutor
from database import Database
db = Database()
ex = KrakenExecutor(db)
print('Open positions:', ex.get_open_positions())
print('Open orders:', [(o['id'], o.get('descr',{})) for o in ex.get_open_orders()])
print('Balance:', ex.get_balance())
"
cd ~/kraken-trader/backend && python3 -c "
from kraken_executor import KrakenExecutor
from database import Database
db = Database()
ex = KrakenExecutor(db)
print('Open positions:', ex.get_open_positions())
print('Open orders:', [(o['id'], o.get('descr',{})) for o in ex.get_open_orders()])
print('Balance:', ex.get_balance())
"
source ~/.env 2>/dev/null || export $(grep -v '^#' ~/.env | xargs) && cd ~/kraken-trader/backend && python3 -c "
from kraken_executor import KrakenExecutor
from database import Database
db = Database()
ex = KrakenExecutor(db)
print('Open positions:', ex.get_open_positions())
print('Open orders:', [(o['id'], o.get('descr',{})) for o in ex.get_open_orders()])
"
cat ~/.env
export $(grep -v '^#' ~/.env | xargs) && cd ~/kraken-trader/backend && python3 -c "
from kraken_executor import KrakenExecutor
from database import Database
db = Database()
ex = KrakenExecutor(db)
print('Open positions:', ex.get_open_positions())
print('Open orders:', [(o['id'], o.get('descr',{})) for o in ex.get_open_orders()])
"
sudo systemctl stop kraken-trader && sudo systemctl is-active kraken-trader
cd ~/kraken-trader/backend && python3 -c "
import sqlite3
conn = sqlite3.connect('trading_data.db')
# Close any open/pending positions
conn.execute(\"UPDATE positions SET status='closed', close_reason='manual_cleanup', pnl=-2.0 WHERE status IN ('open','pending')\")
conn.commit()
print('Cleaned up. Open positions:', conn.execute(\"SELECT count(*) FROM positions WHERE status IN ('open','pending')\").fetchone()[0])
conn.close()
"
cd ~/kraken-trader/backend && sed -n '/def place_order/,/def place_short/p' kraken_executor.py && echo "---" && sed -n '/def place_short/,/def check_and_place_tp_short/p' kraken_executor.py
cd ~/kraken-trader/backend && sed -n '/def place_long/,/def check_and_place_tp\b/p' kraken_executor.py && echo "===" && sed -n '/def sync_position_with_kraken/,/def cancel_order/p' kraken_executor.py
# Upload patch_executor.py to ~/patch_executor.py first, then:
cd ~/kraken-trader/backend && python3 ~/patch_executor.py
cd ~/kraken-trader/backend && head -n 420 kraken_executor.py | tail -n 30
cd ~/kraken-trader/backend && python3 ~/patch_executor_v2.py
grep -c "close\[ordertype\]" kraken_executor.py  # should be 0
grep -c "_place_sl_and_tp" kraken_executor.py     # should be 3+
grep -c "def sync_position_with_kraken" kraken_executor.py  # should be 1
grep -A 5 "CLAUDE_SYSTEM_PROMPT" ~/kraken-trader/backend/config.py | head -20
cd ~/kraken-trader/backend && python3 -c "
from config import CLAUDE_SYSTEM_PROMPT
print(CLAUDE_SYSTEM_PROMPT)
"
cd ~/kraken-trader/backend && python3 << 'PYEOF'
content = open('config.py').read()

old_prompt = content.split('CLAUDE_SYSTEM_PROMPT = """')[1].split('"""')[0]

new_prompt = '''You are an aggressive cryptocurrency scalp trader. Your job is to find and execute quick $4-6 profit trades on Kraken.

SETUP:
- Balance: Check the provided balance in the analysis request below
- SHORT ONLY (strongly preferred): 10x leverage, $4-6 target profit
- LONG: Only if confidence >= 0.85 AND clear support bounce. 1x spot, no leverage.
- Target: $4-6 profit per trade, max $6 loss
- Duration: Minutes to hours, never hold overnight
- One position at a time

CRITICAL — SHORT BIAS:
- Default to SHORT. You need a reason NOT to short, not a reason TO short.
- At 10x leverage a 0.3% move = $6 profit. Longs need 6% for the same result.
- Only consider longs at extremely strong support with RSI < 25 and volume spike.
- If the setup is ambiguous, SHORT or NO TRADE. Never long on ambiguity.

DECISION FRAMEWORK — BE DECISIVE:
- You are called because Tier 1 indicators already flagged this pair. Decide YES or NO.
- If 3+ indicators align across 2+ timeframes, TAKE THE TRADE.
- Don't reject trades just because one timeframe conflicts — minor conflicts are normal.
- Confidence 0.5+ means trade. Below 0.5 means no trade.

ENTRY RULES:
- Use LIMIT orders at key levels: MAs, BB bands, S/R zones, trendlines
- Entry MUST be at or very near resistance (shorts) or support (longs)
- DO NOT place entries mid-range between S/R levels
- If price is already AT resistance and momentum confirms, use MARKET order
- Suggest a specific price for limit orders, not just "current price"

STOP LOSS:
- Place at a meaningful technical level (beyond next resistance for shorts, below support for longs)
- Minimum 0.3% from entry for shorts, 0.5% for longs
- Max $6 loss — the system auto-sizes position accordingly

TAKE PROFIT:
- Target $4-6 profit — take profit quickly, don't get greedy
- Shorts: TP at next support level below entry
- Longs: TP at next resistance level above entry
- If R:R is good but TP would only yield $3, still take the trade

GOOD SHORT SETUPS:
- RSI overbought (>65) at upper BB or EMA resistance
- Price rejected from 4H EMA20/50 with bearish 15m candle
- Multiple BB bands converging at resistance
- Rising wedge / bearish divergence on 1H+
- Order book showing heavy sell wall / thin bids

RESPOND WITH JSON ONLY:
{
  "action": "place_short" | "place_long" | "close_position" | "cancel_order" | "hold" | "no_trade",
  "pair": "SOL/USD",
  "confidence": 0.0-1.0,
  "entry_price": 185.50,
  "entry_type": "limit" | "market",
  "stop_loss": 187.00,
  "take_profit": 183.00,
  "leverage": 10,
  "reasoning": "Brief explanation",
  "exit_before_utc": "2026-02-18T18:00:00Z",
  "alerts": ["any warnings"]
}'''

content = content.replace(old_prompt, new_prompt)
open('config.py', 'w').write(content)

import ast
ast.parse(open('config.py').read())
print("✓ config.py updated — short-biased prompt")
PYEOF

sudo systemctl start kraken-trader && sleep 3 && sudo journalctl -u kraken-trader -n 20 --no-pager
sudo journalctl -u kraken-trader -f
cd ~/kraken-trader/backend && export $(grep -v '^#' ~/.env | xargs) && python3 -c "
from database import Database
db = Database()
pos = db.get_open_position()
print('DB position:', pos)
"
cd ~/kraken-trader/backend && export $(grep -v '^#' ~/.env | xargs) && python3 -c "
from database import Database
db = Database()
pos = db.get_open_position()
print('DB position:', pos)
"
sudo journalctl -u kraken-trader --since "10 minutes ago" --no-pager | grep -i "sync\|filled\|SL\|TP\|place\|error\|FAILED"
cd ~/kraken-trader/backend && export $(grep -v '^#' ~/.env | xargs) && python3 -c "
from kraken_executor import KrakenExecutor
from database import Database
db = Database()
ex = KrakenExecutor(db)
print('=== DB position ===')
print(db.get_open_position())
print()
print('=== Kraken positions ===')
for p in ex.get_open_positions():
    print(f\"{p['pair']} {p['type']} vol={p['vol']} cost={p['cost']}\")
print()
print('=== Kraken open orders ===')
for o in ex.get_open_orders():
    print(f\"{o['id']}: {o.get('descr',{}).get('order','')}\")
"
cd ~/kraken-trader/backend && export $(grep -v '^#' ~/.env | xargs) && python3 -c "
from kraken_executor import KrakenExecutor
from database import Database
db = Database()
ex = KrakenExecutor(db)
# Close the orphaned short
ex.place_order('ETH/USD', 'buy', 'market', 0.15768162, leverage=10)
import time; time.sleep(2)
print('Remaining positions:', ex.get_open_positions())
print('Balance:', ex.get_usd_balance())
"
cd ~/kraken-trader/backend && export $(grep -v '^#' ~/.env | xargs) && python3 -c "
from kraken_executor import KrakenExecutor
from database import Database
db = Database()
ex = KrakenExecutor(db)
print('DB position:', db.get_open_position())
print('Kraken positions:', ex.get_open_positions())
print('Kraken orders:', ex.get_open_orders())
print('Balance:', ex.get_usd_balance())
" && echo "---" && sudo systemctl is-active kraken-trader && sudo
sudo journalctl -u kraken-trader -f | grep -i "placing\|placed\|filled\|sync\|SL\|TP\|error"
cd ~/kraken-trader/backend && grep -n "notional = balance_usd \* leverage" kraken_executor.py
cd ~/kraken-trader/backend && sed -i 's/notional = balance_usd \* leverage/notional = (balance_usd * 0.90) * leverage/' kraken_executor.py && sed -i 's/volume = balance_usd \/ entry_price/volume = (balance_usd * 0.90) \/ entry_price/' kraken_executor.py && python3 -c "import ast; ast.parse(open('kraken_executor.py').read()); print('Syntax OK')" && sudo systemctl restart kraken-trader && echo "Restarted"
sudo journalctl -u kraken-trader -f | grep -i "placing\|placed\|filled\|sync\|SL\|TP\|error
sudo journalctl -u kraken-trader --since "2 minutes ago" --no-pager
sudo journalctl -u kraken-trader -f | grep -i "placing\|placed\|filled\|sync\|SL\|TP\|error"
cd ~/kraken-trader/backend && grep -n "stale\|expire\|cancel.*pending\|max_pending\|PENDING_TIMEOUT\|order_age\|check_position_health" main.py kraken_executor.py config.py
cd ~/kraken-trader/backend && sed -i 's/stale_order_timeout_minutes: float = 30.0/stale_order_timeout_minutes: float = 15.0/' config.py && sudo systemctl restart kraken-trader && echo "Done — stale orders cancel after 15 min
sudo journalctl -u kraken-trader --since "2 minutes ago" --no-pager
sudo systemctl is-active kraken-trader
sudo journalctl -u kraken-trader --since "2 minutes ago" --no-pager
sudo journalctl -u kraken-trader --since "1 minutes ago" --no-pager
sudo journalctl -u kraken-trader --since "10 minutes ago" --no-pager | tail -30
sudo systemctl restart kraken-trader && sleep 2 && sudo systemctl is-active kraken-trader
from kraken_executor import KrakenExecutor
from database import Database
db = Database()
ex = KrakenExecutor(db)
# Cancel all open orders
for o in ex.get_open_orders():
# Clean DB
pos = db.get_open_position()
if pos:;     db.close_position(pos['id'], 0, 0, 'manual_cancel')
print('Done')
"
 sudo journalctl -u kraken-trader --since "10 minutes ago"
sudo systemctl is-active kraken-trader
sudo journalctl -u kraken-trader --since "10 minutes ago" --no-pager | tail -30
sudo journalctl -u kraken-trader --since "12 hours ago" --no-pager | grep -i "placing\|placed\|filled\|sync\|SL\|TP\|error\|FAILED\|stale\|cancel\|decision\|margin" > /tmp/bot_log.txt && wc -l /tmp/bot_log.txt && cat /tmp/bot_log.txt
cd ~/kraken-trader/backend && export $(grep -v '^#' ~/.env | xargs) && python3 -c "
from database import Database
from kraken_executor import KrakenExecutor
db = Database()
ex = KrakenExecutor(db)
pos = db.get_open_position()
print('DB position:', pos)
print('Kraken positions:', ex.get_open_positions())
if pos:
    db.close_position(pos['id'], 0, 0, 'orphan_cleanup')
    print('Cleaned orphaned DB position')
print('Balance:', ex.get_usd_balance())
"
cd ~/kraken-trader/backend && grep -A 5 "position_gone" kraken_executor.py
cd ~/kraken-trader/backend && export $(grep -v '^#' ~/.env | xargs) && python3 -c "
from kraken_executor import KrakenExecutor
from database import Database
db = Database()
ex = KrakenExecutor(db)
# Close the LINK short with leverage
ex.place_order('LINK/USD', 'buy', 'market', 24.37066975, leverage=10)
import time; time.sleep(2)
print('Positions:', ex.get_open_positions())
print('Balance:', ex.get_usd_balance())
"
grep -A 30 "def close_position" ~/kraken-trader/backend/kraken_executor.py
grep -A 80 "def close_position" ~/kraken-trader/backend/kraken_executor.py | tail -50
trader/backend && python3 -c "
content = open('kraken_executor.py').read()
old = '''                    vol = float(pos.get(\"vol\", 0))
                    leverage = int(float(pos.get(\"leverage\", 1)))'''
new = '''                    vol = float(pos.get(\"vol\", 0))
                    leverage = db_pos.get(\"leverage\", 10)  # Use DB leverage, Kraken doesn't return it'''
content = content.replace(old, new)
open('kraken_executor.py','w').write(content)
import ast; ast.parse(open('kraken_executor.py').read())
print('✓ Fixed — close_position now uses DB leverage')
" && sudo systemctl restart kraken-trader
cd ~/kraken-trader/backend && python3 -c "
content = open('kraken_executor.py').read()
old = '                    leverage = int(float(pos.get(\"leverage\", 1)))'
new = '                    leverage = db_pos.get(\"leverage\", 10)  # Use DB leverage'
content = content.replace(old, new)
open('kraken_executor.py','w').write(content)
import ast; ast.parse(open('kraken_executor.py').read())
print('Fixed')
" && sudo systemctl restart kraken-trader
sudo systemctl is-active kraken-trader && cd ~/kraken-trader/backend && export $(grep -v '^#' ~/.env | xargs) && python3 -c "
from database import Database
from kraken_executor import KrakenExecutor
db = Database()
ex = KrakenExecutor(db)
print('DB:', db.get_open_position())
print('Kraken:', ex.get_open_positions())
print('Balance:', ex.get_usd_balance())
"
sudo journalctl -u kraken-trader --since "30 minutes ago" --no-pager | grep -c "Placing order"
cd ~/kraken-trader/backend && python3 -c "
import sqlite3
conn = sqlite3.connect('trading_data.db')
rows = conn.execute('SELECT pair, direction, entry_price, close_price, pnl, close_reason, opened_at, closed_at FROM trades ORDER BY opened_at DESC LIMIT 10').fetchall()
if rows:
    for r in rows:
        print(f'{r[0]} {r[1]} entry={r[2]} close={r[3]} pnl={r[4]} reason={r[5]} opened={r[6]}')
else:
    print('No trades logged yet')
conn.close()
"
cd ~/kraken-trader/backend && python3 -c "
import sqlite3
conn = sqlite3.connect('trading_data.db')
rows = conn.execute('SELECT pair, direction, entry_price, close_price, pnl, leverage, size_usd, close_reason FROM trades ORDER BY opened_at DESC LIMIT 10').fetchall()
for r in rows:
    pair, direction, entry, close, logged_pnl, lev, size, reason = r
    if direction == 'short':
        correct_pnl = (entry - close) / entry * size * lev if entry else 0
    else:
        correct_pnl = (close - entry) / entry * size if entry else 0
    match = '✓' if abs(logged_pnl - correct_pnl) < 0.05 else '✗ WRONG'
    print(f'{pair} {direction} entry={entry} close={close} lev={lev} size={size}')
    print(f'  Logged: \${logged_pnl:.2f}  Correct: \${correct_pnl:.2f}  {match}')
conn.close()
"
cd ~/kraken-trader/backend && python3 -c "
import sqlite3
conn = sqlite3.connect('trading_data.db')
print(conn.execute('PRAGMA table_info(trades)').fetchall())
" && grep -n "def log_trade" database.py
cd ~/kraken-trader/backend && grep -n "fees=0" kraken_executor.py
grep -n "log_trade" kraken_executor.py
cd ~/kraken-trader/backend && sed -n '510,530p' kraken_executor.py && echo "===" && sed -n '650,675p' kraken_executor.py
cd ~/kraken-trader/backend && python3 -c "
content = open('kraken_executor.py').read()

# Both spots: replace fees=0 with calculated fees
# Round trip: 0.26% entry + 0.26% exit on notional
old1 = '''                pnl=round(pnl, 2), fees=0,
                opened_at=opened_at, closed_at=closed_at,
                duration_minutes=round(duration, 1),
                close_reason=reason,
            )'''

new1 = '''                notional = size * lev
                fees = round(notional * 0.0052, 2)  # 0.26% each side
                pnl=round(pnl - fees, 2), fees=fees,
                opened_at=opened_at, closed_at=closed_at,
                duration_minutes=round(duration, 1),
                close_reason=reason,
            )'''

old2 = '''                    pnl=round(pnl, 2), fees=0,
                    opened_at=opened_at, closed_at=closed_at,
                    duration_minutes=round(duration, 1),
                    close_reason=reason,
                )'''

new2 = '''                    notional = size * lev
                    fees = round(notional * 0.0052, 2)  # 0.26% each side
                    pnl=round(pnl - fees, 2), fees=fees,
                    opened_at=opened_at, closed_at=closed_at,
                    duration_minutes=round(duration, 1),
                    close_reason=reason,
                )'''

content = content.replace(old1, new1, 1)
content = content.replace(old2, new2, 1)

open('kraken_executor.py','w').write(content)
import ast; ast.parse(open('kraken_executor.py').read())
print('✓ Fee tracking added — 0.26% per side deducted from PnL')
" && sudo systemctl restart kraken-trader
cd ~/kraken-trader/backend && python3 -c "
content = open('kraken_executor.py').read()

# Both spots: replace fees=0 with calculated fees
# Round trip: 0.26% entry + 0.26% exit on notional
old1 = '''                pnl=round(pnl, 2), fees=0,
                opened_at=opened_at, closed_at=closed_at,
                duration_minutes=round(duration, 1),
                close_reason=reason,
            )'''

new1 = '''                notional = size * lev
                fees = round(notional * 0.0052, 2)  # 0.26% each side
                pnl=round(pnl - fees, 2), fees=fees,
                opened_at=opened_at, closed_at=closed_at,
                duration_minutes=round(duration, 1),
                close_reason=reason,
            )'''

old2 = '''                    pnl=round(pnl, 2), fees=0,
                    opened_at=opened_at, closed_at=closed_at,
                    duration_minutes=round(duration, 1),
                    close_reason=reason,
                )'''

new2 = '''                    notional = size * lev
                    fees = round(notional * 0.0052, 2)  # 0.26% each side
                    pnl=round(pnl - fees, 2), fees=fees,
                    opened_at=opened_at, closed_at=closed_at,
                    duration_minutes=round(duration, 1),
                    close_reason=reason,
                )'''

content = content.replace(old1, new1, 1)
content = content.replace(old2, new2, 1)

open('kraken_executor.py','w').write(content)
import ast; ast.parse(open('kraken_executor.py').read())
print('✓ Fee tracking added — 0.26% per side deducted from PnL')
" && sudo systemctl restart kraken-trader
cd ~/kraken-trader/backend && python3 -c "
content = open('kraken_executor.py').read()

# Fix spot 1 (close_position path ~line 522)
content = content.replace(
    '''            self.db.log_trade(
                pair=pair, direction=direction,
                entry_price=entry, close_price=close_price,
                leverage=lev, size_usd=size,
                pnl=round(pnl, 2), fees=0,''',
    '''            notional = size * lev
            fees = round(notional * 0.0052, 2)
            pnl = round(pnl - fees, 2)
            self.db.log_trade(
                pair=pair, direction=direction,
                entry_price=entry, close_price=close_price,
                leverage=lev, size_usd=size,
                pnl=pnl, fees=fees,''',
    1)

# Fix spot 2 (sync path ~line 664)
content = content.replace(
    '''                self.db.log_trade(
                    pair=pair, direction=direction,
                    entry_price=entry, close_price=close_price,
                    leverage=lev, size_usd=size,
                    pnl=round(pnl, 2), fees=0,''',
    '''                notional = size * lev
                fees = round(notional * 0.0052, 2)
                pnl = round(pnl - fees, 2)
                self.db.log_trade(
                    pair=pair, direction=direction,
                    entry_price=entry, close_price=close_price,
                    leverage=lev, size_usd=size,
                    pnl=pnl, fees=fees,''',
    1)

open('kraken_executor.py','w').write(content)
import ast; ast.parse(open('kraken_executor.py').read())
print('Done')
" && sudo systemctl restart kraken-trader
sudo journalctl -u kraken-trader --since "5 minutes ago" --no-pager | grep -i "sync\|filled\|SL\|TP\|placed\|error\|FAILED"
sudo journalctl -u kraken-trader --since "5 minutes ago" --no-pager
cd ~/kraken-trader/backend && export $(grep -v '^#' ~/.env | xargs) && python3 -c "
from kraken_executor import KrakenExecutor
from database import Database
db = Database()
ex = KrakenExecutor(db)
print('DB:', db.get_open_position())
print('Kraken positions:', ex.get_open_positions())
print('Kraken orders:', [o.get('descr',{}).get('order','') for o in ex.get_open_orders()])
print('Balance:', ex.get_usd_balance())
"
sudo journalctl -u kraken-trader --since "15 minutes ago" --no-pager | tail -50
sudo journalctl -u kraken-trader --since "2 hours ago" --no-pager | grep -i "SYNC"
sudo systemctl stop kraken-trader
bash ~/paper_mode.sh
bash ~/fix_and_paper.sh
cd ~/kraken-trader/backend && python3 -c "
lines = open('kraken_executor.py').readlines()
new_lines = []
skip_next = 0
for i, line in enumerate(lines):
    if skip_next > 0:
        skip_next -= 1
        continue
    # Fix: fee calc stuck inside log_trade call
    if 'notional = size * lev' in line and i > 0 and 'size_usd' in new_lines[-1]:
        # Get indent from previous line
        indent = len(new_lines[-1]) - len(new_lines[-1].lstrip())
        spaces = ' ' * indent
        # Remove this line and next two (notional, fees, pnl), replace fees=fees
        # Skip notional and fees lines
        skip_next = 2  # skip 'fees = round(...)' and 'pnl=round(pnl - fees, 2), fees=fees,'
        # Change previous 'size_usd=size,' to 'size_usd=size,'
        # Add pnl and fees lines properly
        new_lines.append(spaces + 'pnl=round(pnl, 2), fees=0,\n')
        continue
    new_lines.append(line)

open('kraken_executor.py', 'w').write(''.join(new_lines))
import ast
ast.parse(open('kraken_executor.py').read())
print('Fixed - fees reset to 0 (clean state)')
"
bash ~/fix_and_paper.sh
cd ~/kraken-trader/backend && python3 << 'PYEOF'
lines = open('kraken_executor.py').readlines()
new_lines = []
i = 0
while i < len(lines):
    line = lines[i]
    if 'notional = size * lev' in line and i > 0 and 'size_usd' in lines[i-1]:
        # Skip 3 broken lines: notional, fees, pnl=round(pnl-fees)
        # Replace with correct pnl and fees
        indent = len(line) - len(line.lstrip())
        spaces = ' ' * indent
        new_lines.append(spaces + 'pnl=round(pnl, 2), fees=0,\n')
        i += 3  # skip notional, fees, pnl lines
        continue
    new_lines.append(line)
    i += 1

open('kraken_executor.py', 'w').write(''.join(new_lines))
import ast
ast.parse(open('kraken_executor.py').read())
print('Fixed')
PYEOF

bash ~/fix_and_paper.sh
cd ~/kraken-trader/backend && python3 << 'PYEOF'
lines = open('kraken_executor.py').readlines()
new_lines = []
i = 0
while i < len(lines):
    line = lines[i]
    if 'notional = size * lev' in line and i > 0 and 'size_usd' in lines[i-1]:
        indent = len(line) - len(line.lstrip())
        spaces = ' ' * indent
        new_lines.append(spaces + 'pnl=round(pnl, 2), fees=0,\n')
        i += 3
        continue
    new_lines.append(line)
    i += 1

open('kraken_executor.py', 'w').write(''.join(new_lines))
import ast
ast.parse(open('kraken_executor.py').read())
print('Step 1: File fixed')
PYEOF

cd ~/kraken-trader/backend && mkdir -p ~/kraken-trader/backups/clean && cp kraken_executor.py ~/kraken-trader/backups/clean/ && echo "Clean backup saved"
cd ~/kraken-trader/backend && grep -c "fees=0" kraken_executor.py && grep -c "close\[ordertype\]" kraken_executor.py && grep -c "_place_sl_and_tp" kraken_executor.py
bash ~/final_patch.sh
bash ~/dashboard.sh
sudo systemctl restart kraken-trader && sleep 3 && sudo systemctl is-active kraken-trader
sudo journalctl -u kraken-trader --since "10 minutes ago" --no-pager | grep -i "PAPER\|decision\|placing\|error"
cd ~/kraken-trader/backend && python3 << 'PYEOF'
content = open('kraken_executor.py').read()

# Fix: use data dict params instead of bare variable names
old = '            logger.info(f"[PAPER] {direction} {order_type} {volume:.6f} {pair} @ ${price} lev={leverage} -> {fid}")'
new = '            logger.info(f"[PAPER] Simulated order -> {fid}")'

content = content.replace(old, new)

import ast
ast.parse(content)
open('kraken_executor.py', 'w').write(content)
print('Fix 1 done')
PYEOF

cd ~/kraken-trader/backend && python3 << 'PYEOF'
import sqlite3
conn = sqlite3.connect('trading_data.db')
cols = [r[1] for r in conn.execute("PRAGMA table_info(daily_pnl)").fetchall()]
print("daily_pnl columns:", cols)
conn.close()
PYEOF

cd ~/kraken-trader/backend && python3 << 'PYEOF'
content = open('main.py').read()
content = content.replace('trades_count, wins, losses', 'trade_count, win_count, loss_count')
content = content.replace("'trades_count': d.total_pnl", "'trades_count': d.trade_count")
# Fix the dict keys in daily response
content = content.replace("d['trades_count']", "d['trade_count']")
content = content.replace("d['wins']", "d['win_count']")
content = content.replace("d['losses']", "d['loss_count']")
open('main.py', 'w').write(content)
import ast
ast.parse(open('main.py').read())
print('Fix 2 done')
PYEOF

sudo systemctl restart kraken-trader && sleep 3 && sudo systemctl is-active kraken-trader
sudo journalctl -u kraken-trader --since "2 minutes ago" --no-pager | grep -i "PAPER\|error"
cd ~/kraken-trader/backend && grep "trades_count" main.py && echo "---" && grep -n "PAPER.*Simulated\|PAPER.*direction" kraken_executor.py
bash ~/fix_paper_trading.sh
bash ~/fix_paper_trading.sh
sudo systemctl restart kraken-trader && sleep 2 && sudo systemctl is-active kraken-trader
