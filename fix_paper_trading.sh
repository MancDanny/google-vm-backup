#!/bin/bash
# KrakenAI Trader — Paper Trading Bug Fix Script
# Run with: bash ~/fix_paper_trading.sh
set -e

BACKEND=~/kraken-trader/backend
DB=$BACKEND/trading_data.db
LOG=/tmp/paper_fix_$(date +%Y%m%d_%H%M%S).log

echo "=== KrakenAI Paper Trading Fix ===" | tee $LOG
echo "Started: $(date)" | tee -a $LOG

# ── STEP 0: Backup ──────────────────────────────────────────────────────────
echo "" | tee -a $LOG
echo "[1/6] Backing up files..." | tee -a $LOG
cp $BACKEND/kraken_executor.py $BACKEND/kraken_executor.py.bak
cp $BACKEND/main.py $BACKEND/main.py.bak
echo "    Backups created (.bak)" | tee -a $LOG

# ── STEP 1: Diagnose current PAPER block in kraken_executor.py ───────────────
echo "" | tee -a $LOG
echo "[2/6] Diagnosing place_order PAPER block..." | tee -a $LOG
grep -n "PAPER" $BACKEND/kraken_executor.py | tee -a $LOG
echo "---" | tee -a $LOG
grep -n -A 8 "if PAPER_TRADING" $BACKEND/kraken_executor.py | head -50 | tee -a $LOG

# ── STEP 2: Rewrite place_order paper block correctly ───────────────────────
echo "" | tee -a $LOG
echo "[3/6] Fixing place_order PAPER block..." | tee -a $LOG

python3 << 'PYFIX'
import ast, re

path = "/home/danliamcorris/kraken-trader/backend/kraken_executor.py"
with open(path) as f:
    src = f.read()

# Find the place_order method and check if PAPER block is broken
# We'll replace the PAPER block entirely with a correct version

# Pattern: find "if PAPER_TRADING:" inside place_order and replace everything
# up to the next major section with correct code

old_block = None

# Look for the paper trading block pattern (multiple variants due to past edits)
patterns = [
    # Pattern 1: block before params are processed
    r'(        if PAPER_TRADING:.*?return ["\']PAPER-[^\'\"]+[\'"][^\n]*\n)',
    # Pattern 2: block with fake_id
    r'(        if PAPER_TRADING:[\s\S]*?return fake_id\n)',
]

for pat in patterns:
    m = re.search(pat, src, re.MULTILINE)
    if m:
        old_block = m.group(0)
        print(f"Found PAPER block ({len(old_block)} chars):")
        print(old_block[:300])
        break

correct_block = '''        if PAPER_TRADING:
            import random, string
            fake_id = "PAPER-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
            self.logger.info(f"[PAPER] Simulated order: {pair} {direction} {order_type} vol={volume} price={price} fake_id={fake_id}")
            return fake_id

'''

if old_block:
    new_src = src.replace(old_block, correct_block, 1)
    if new_src == src:
        print("WARNING: replace did not change file — block may differ. Trying manual fix...")
    else:
        # Verify syntax
        try:
            ast.parse(new_src)
            with open(path, 'w') as f:
                f.write(new_src)
            print("FIXED: place_order PAPER block replaced successfully")
        except SyntaxError as e:
            print(f"SYNTAX ERROR after fix: {e} — keeping original")
else:
    # No broken block found — check if a correct one already exists
    if "PAPER-" in src and "fake_id" in src:
        print("Paper block looks OK already — verifying syntax...")
        try:
            ast.parse(src)
            print("Syntax OK — no change needed")
        except SyntaxError as e:
            print(f"Syntax error in existing file: {e}")
    else:
        print("No PAPER block found at all — need to add one")
        # Find place_order def and inject after signature
        # Find the line with "def place_order" 
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == 'place_order':
                print(f"place_order starts at line {node.lineno}")
                lines = src.splitlines(keepends=True)
                # Insert after the def line + docstring
                insert_after = node.lineno  # will refine below
                print(f"Will need manual insertion at line {insert_after}")
                break
PYFIX

# ── STEP 3: Fix dashboard column names ───────────────────────────────────────
echo "" | tee -a $LOG
echo "[4/6] Fixing dashboard column names in main.py..." | tee -a $LOG

python3 << 'PYFIX2'
import ast

path = "/home/danliamcorris/kraken-trader/backend/main.py"
with open(path) as f:
    src = f.read()

changed = False

# Fix wrong column names
replacements = [
    ("trades_count", "trade_count"),
    ('"wins"',       '"win_count"'),
    ('"losses"',     '"loss_count"'),
    ("'wins'",       "'win_count'"),
    ("'losses'",     "'loss_count'"),
]

for old, new in replacements:
    if old in src:
        src = src.replace(old, new)
        print(f"  Replaced: {old} -> {new}")
        changed = True

if changed:
    try:
        ast.parse(src)
        with open(path, 'w') as f:
            f.write(src)
        print("FIXED: main.py column names corrected")
    except SyntaxError as e:
        print(f"SYNTAX ERROR: {e} — reverting")
else:
    print("Column names already correct — no change needed")
PYFIX2

# ── STEP 4: Fix fee tracking ──────────────────────────────────────────────────
echo "" | tee -a $LOG
echo "[5/6] Checking fee tracking in kraken_executor.py..." | tee -a $LOG

python3 << 'PYFIX3'
import ast, re

path = "/home/danliamcorris/kraken-trader/backend/kraken_executor.py"
with open(path) as f:
    src = f.read()

bad_fees = src.count("fees=0")
good_fees = src.count("fees=fees")

print(f"  fees=0 occurrences: {bad_fees}  (want: 0)")
print(f"  fees=fees occurrences: {good_fees}  (want: 2)")

if bad_fees > 0:
    print("  WARNING: fees=0 found — fees not being calculated properly")
    # Show context
    for m in re.finditer(r'.{0,60}fees=0.{0,60}', src):
        print(f"    Line context: ...{m.group()}...")
else:
    print("  Fee tracking looks OK")
PYFIX3

# ── STEP 5: Ensure paper_balance table exists ─────────────────────────────────
echo "" | tee -a $LOG
echo "[6/6] Ensuring paper_balance table in DB..." | tee -a $LOG

sqlite3 $DB << 'SQL'
CREATE TABLE IF NOT EXISTS paper_balance (
    id INTEGER PRIMARY KEY,
    balance REAL NOT NULL DEFAULT 100.0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
INSERT OR IGNORE INTO paper_balance (id, balance) VALUES (1, 100.0);
SELECT 'Paper balance: $' || balance FROM paper_balance WHERE id=1;
SQL

# ── STEP 6: Verify PAPER_TRADING flag ────────────────────────────────────────
echo "" | tee -a $LOG
echo "[CHECK] PAPER_TRADING setting in config.py:" | tee -a $LOG
grep "PAPER_TRADING" $BACKEND/config.py | tee -a $LOG

# ── STEP 7: Clear pyc cache and restart ──────────────────────────────────────
echo "" | tee -a $LOG
echo "[RESTART] Clearing cache and restarting bot..." | tee -a $LOG
find $BACKEND -name "*.pyc" -delete 2>/dev/null && echo "    .pyc files cleared"
sudo systemctl restart kraken-trader
sleep 4
echo "" | tee -a $LOG
echo "=== Status after restart ===" | tee -a $LOG
sudo systemctl status kraken-trader --no-pager -l | tee -a $LOG

echo "" | tee -a $LOG
echo "=== DONE ===" | tee -a $LOG
echo "Log saved to: $LOG"
echo ""
echo "To check live logs run:"
echo "  sudo journalctl -u kraken-trader -f"
echo ""
echo "Dashboard: http://34.30.142.173:8080/dashboard"
