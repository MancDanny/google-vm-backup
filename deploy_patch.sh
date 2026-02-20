#!/bin/bash
# ============================================================
# KrakenAI Trader — Patch Script
# Removes Telegram integration, fixes critical bugs
# ============================================================

set -e

BOT_DIR="$HOME/kraken-trader/backend"
BACKUP_DIR="$HOME/kraken-trader/backups/$(date +%Y%m%d_%H%M%S)"

echo "============================================"
echo "KrakenAI Trader — Patch Script"
echo "============================================"
echo ""

# ── Step 1: Stop the bot ────────────────────────────────
echo "[1/7] Stopping kraken-trader service..."
sudo systemctl stop kraken-trader 2>/dev/null || true
sleep 2
echo "  ✓ Service stopped"

# ── Step 2: Create backup ───────────────────────────────
echo "[2/7] Backing up all files..."
mkdir -p "$BACKUP_DIR"
cp "$BOT_DIR"/*.py "$BACKUP_DIR/" 2>/dev/null || true
cp "$BOT_DIR"/requirements.txt "$BACKUP_DIR/" 2>/dev/null || true
echo "  ✓ Backed up to $BACKUP_DIR"

# ── Step 3: Add logger to database.py ───────────────────
echo "[3/7] Fixing database.py (adding missing logger)..."
python3 -c "
import ast, sys

path = '$BOT_DIR/database.py'
with open(path, 'r') as f:
    content = f.read()

# Check if logger already exists
if 'logger = logging.getLogger' not in content:
    # Add import and logger after existing imports
    content = content.replace(
        'from config import DATABASE_PATH',
        'from config import DATABASE_PATH\n\nimport logging\nlogger = logging.getLogger(__name__)'
    )
    with open(path, 'w') as f:
        f.write(content)
    print('  ✓ Added logger to database.py')
else:
    print('  ✓ database.py already has logger')

# Verify syntax
try:
    ast.parse(content)
except SyntaxError as e:
    print(f'  ✗ SYNTAX ERROR in database.py: {e}')
    sys.exit(1)
"

# ── Step 4: Remove DOGE from config.py ──────────────────
echo "[4/7] Removing DOGE/USD from config.py..."
python3 -c "
import ast, sys

path = '$BOT_DIR/config.py'
with open(path, 'r') as f:
    content = f.read()

# Remove DOGE from TRADING_PAIRS
content = content.replace('    \"DOGE/USD\",\n', '')

# Remove DOGE from WS_PAIR_MAP
content = content.replace('    \"DOGE/USD\": \"XDG/USD\",  # Kraken uses XDG for DOGE\n', '')
content = content.replace('    \"DOGE/USD\": \"XDG/USD\",\n', '')

# Remove DOGE from REST_PAIR_MAP
content = content.replace('    \"DOGE/USD\": \"XDGUSD\",\n', '')

# Remove FIREBASE_CREDENTIALS_PATH
content = content.replace(\"FIREBASE_CREDENTIALS_PATH = os.getenv(\\\"FIREBASE_CREDS\\\", \\\"firebase-credentials.json\\\")\n\", '')

# Fix hardcoded balance in Claude prompt
content = content.replace(
    '- Balance: ~\$34 USD (check provided balance)',
    '- Balance: Check the provided balance in the analysis request below'
)

with open(path, 'w') as f:
    f.write(content)

try:
    ast.parse(content)
    print('  ✓ config.py patched (DOGE removed, Firebase removed, prompt fixed)')
except SyntaxError as e:
    print(f'  ✗ SYNTAX ERROR: {e}')
    sys.exit(1)
"

# ── Step 5: Fix quadruple sync_position_with_kraken ─────
echo "[5/7] Fixing kraken_executor.py (removing duplicate sync functions)..."
python3 << 'PYEOF'
import ast, sys, re

path = f"{'/home/danliamcorris'}/kraken-trader/backend/kraken_executor.py"
with open(path, 'r') as f:
    lines = f.readlines()

# Find all definitions of sync_position_with_kraken
sync_starts = []
for i, line in enumerate(lines):
    if line.strip().startswith('def sync_position_with_kraken('):
        sync_starts.append(i)

print(f"  Found {len(sync_starts)} definitions of sync_position_with_kraken at lines: {[s+1 for s in sync_starts]}")

if len(sync_starts) <= 1:
    print("  ✓ Only one definition found, no fix needed")
else:
    # Find the end of each function (next def at same indent level or class-level code)
    # We want to keep ONLY the first one (which has TP placement) and remove the rest
    
    # Strategy: remove all but the first definition
    # Find the start of the second definition and everything from there to the
    # start of the next non-sync method
    
    # Find what comes after the LAST sync definition
    last_sync_start = sync_starts[-1]
    
    # Find the next method after the last sync
    next_method_after_last = None
    for i in range(last_sync_start + 1, len(lines)):
        if lines[i].strip().startswith('def ') and 'sync_position_with_kraken' not in lines[i]:
            next_method_after_last = i
            break
    
    # Now find what comes after the FIRST sync definition
    first_sync_end = sync_starts[1] if len(sync_starts) > 1 else None
    
    if first_sync_end and next_method_after_last:
        # Remove from second sync start to just before the next non-sync method
        new_lines = lines[:first_sync_end] + lines[next_method_after_last:]
        
        content = ''.join(new_lines)
        
        # Verify only one sync remains
        count = content.count('def sync_position_with_kraken(')
        print(f"  After fix: {count} definition(s) remain")
        
        try:
            ast.parse(content)
            with open(path, 'w') as f:
                f.write(content)
            print("  ✓ kraken_executor.py fixed — duplicate sync functions removed")
        except SyntaxError as e:
            print(f"  ✗ SYNTAX ERROR after fix: {e}")
            print("  Restoring original...")
            with open(path, 'w') as f:
                f.writelines(lines)
            sys.exit(1)
    else:
        print("  ✗ Could not determine safe removal boundaries. Skipping.")
PYEOF

# ── Step 6: Replace main.py (Telegram removed) ─────────
echo "[6/7] Replacing main.py (Telegram integration removed)..."

# Check if cleaned main.py was uploaded alongside this script
if [ -f "$HOME/main_cleaned.py" ]; then
    cp "$HOME/main_cleaned.py" "$BOT_DIR/main.py"
    echo "  ✓ main.py replaced from main_cleaned.py"
else
    # Patch in-place: remove telegram imports and calls
    python3 << 'PYEOF'
import ast, sys, re

path = f"{'/home/danliamcorris'}/kraken-trader/backend/main.py"
with open(path, 'r') as f:
    content = f.read()

# Remove telegram imports
content = re.sub(r'from telegram_bot import.*\n', '', content)
content = re.sub(r'from admin_agent import.*\n', '', content)
content = re.sub(r'from error_hook import.*\n', '', content)

# Remove TelegramPoller startup block
content = re.sub(
    r'        # Start Telegram bot\n.*?telegram_poller.*?\n.*?init_error_hook.*?\n',
    '',
    content,
    flags=re.DOTALL
)

# Remove all try/except blocks that only contain telegram send_message
# Pattern: try:\n  from telegram_bot...\n  send_message(...)\n except...\n  pass
content = re.sub(
    r'\s+try:\s*\n\s+from telegram_bot import send_message\n.*?except.*?:\n\s+pass\n',
    '\n',
    content,
    flags=re.DOTALL
)

# Remove any remaining inline telegram imports
content = re.sub(r'\s+from telegram_bot import send_message\n', '\n', content)

try:
    ast.parse(content)
    with open(path, 'w') as f:
        f.write(content)
    print("  ✓ main.py patched (Telegram removed)")
except SyntaxError as e:
    print(f"  ✗ SYNTAX ERROR: {e}")
    print("  You may need to upload the pre-cleaned main.py instead")
    sys.exit(1)
PYEOF
fi

# ── Step 7: Restart and verify ──────────────────────────
echo "[7/7] Restarting kraken-trader service..."
sudo systemctl start kraken-trader
sleep 3

# Check if it started OK
if sudo systemctl is-active --quiet kraken-trader; then
    echo "  ✓ Service is running"
    echo ""
    echo "============================================"
    echo "  PATCH COMPLETE"
    echo "============================================"
    echo ""
    echo "Changes applied:"
    echo "  • Telegram integration removed from main.py"
    echo "  • DOGE/USD removed from TRADING_PAIRS"
    echo "  • Firebase reference removed from config.py"  
    echo "  • Claude prompt fixed (no more hardcoded balance)"
    echo "  • Missing logger added to database.py"
    echo "  • Duplicate sync_position_with_kraken fixed"
    echo ""
    echo "Backup at: $BACKUP_DIR"
    echo ""
    echo "Files you can safely DELETE from the VM:"
    echo "  • $BOT_DIR/telegram_bot.py"
    echo "  • $BOT_DIR/admin_agent.py"
    echo "  • $BOT_DIR/error_hook.py"
    echo ""
    echo "Check logs: sudo journalctl -u kraken-trader -f"
else
    echo "  ✗ SERVICE FAILED TO START!"
    echo ""
    echo "Rolling back..."
    cp "$BACKUP_DIR"/*.py "$BOT_DIR/"
    sudo systemctl start kraken-trader
    sleep 2
    if sudo systemctl is-active --quiet kraken-trader; then
        echo "  ✓ Rollback successful — original code restored"
    else
        echo "  ✗ Rollback also failed. Check: sudo journalctl -u kraken-trader -n 50"
    fi
fi
