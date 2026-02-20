#!/bin/bash
# KrakenAI Admin Agent + Telegram Bot Setup
# Run this on the VM: bash setup_admin.sh

set -e

BOT_DIR="/home/danliamcorris/kraken-trader/backend"
BACKUP_DIR="/home/danliamcorris/kraken-trader/backups"

echo "=== KrakenAI Admin Agent Setup ==="

# 1. Create backup dir
mkdir -p "$BACKUP_DIR"
echo "✓ Backup directory created"

# 2. Copy agent files
cp admin_agent.py "$BOT_DIR/admin_agent.py"
cp telegram_bot.py "$BOT_DIR/telegram_bot.py"
cp error_hook.py "$BOT_DIR/error_hook.py"
echo "✓ Agent files copied"

# 3. Add Telegram env vars to .env
ENV_FILE="/home/danliamcorris/.env"

# Remove old entries if they exist
sed -i '/^TELEGRAM_TOKEN/d' "$ENV_FILE"
sed -i '/^TELEGRAM_CHAT_ID/d' "$ENV_FILE"

echo "TELEGRAM_TOKEN=8202680392:AAGAlWdvgVL5iIcXGu1VVNYjd_z4fEZ-GVI" >> "$ENV_FILE"
echo "TELEGRAM_CHAT_ID=1662434192" >> "$ENV_FILE"
echo "✓ Telegram credentials added to .env"

# 4. Patch main.py to import and start Telegram bot
echo ""
echo "=== Patching main.py ==="
python3 << 'PATCHEOF'
import re

with open('/home/danliamcorris/kraken-trader/backend/main.py', 'r') as f:
    content = f.read()

# Check if already patched
if 'telegram_bot' in content:
    print("main.py already patched, skipping")
    exit(0)

# Add imports after existing imports
import_patch = '''
# ── Admin Agent + Telegram ────────────────────────────────────────────────────
from telegram_bot import TelegramPoller, send_trade_notification, send_error_notification, send_pnl_notification
from admin_agent import run_agent
from error_hook import init_error_hook, trigger_agent_on_error
'''

# Find a good place to insert — after the last existing import
content = re.sub(
    r'(^import .*$|^from .*$)(\n(?!import|from))',
    lambda m: m.group(0) + import_patch if 'logger' in m.group(0) else m.group(0),
    content, count=1, flags=re.MULTILINE
)

# Add Telegram poller start in the run() method after "Trading bot started" or similar
telegram_start = '''
        # Start Telegram bot
        telegram_poller = TelegramPoller(agent_runner=run_agent)
        telegram_poller.start()
        init_error_hook(run_agent, lambda msg: telegram_poller and __import__('telegram_bot').send_message(msg))
'''

# Insert after the initial data fetch complete log line
content = content.replace(
    'logger.info("Initial data fetch complete.")',
    'logger.info("Initial data fetch complete.")' + telegram_start
)

with open('/home/danliamcorris/kraken-trader/backend/main.py', 'w') as f:
    f.write(content)

print("✓ main.py patched")
PATCHEOF

# 5. Install python-telegram dependency check (we use urllib so none needed)
echo "✓ No extra dependencies needed (using urllib)"

# 6. Reload systemd and restart
echo ""
echo "=== Restarting service ==="
sudo systemctl daemon-reload
sudo systemctl restart kraken-trader
sleep 3

# 7. Check it started
STATUS=$(sudo systemctl is-active kraken-trader)
if [ "$STATUS" = "active" ]; then
    echo "✓ kraken-trader is running"
else
    echo "✗ kraken-trader failed to start — check logs:"
    sudo journalctl -u kraken-trader -n 30 --no-pager
fi

echo ""
echo "=== Setup complete ==="
echo "Check your Telegram — you should receive an online notification."
echo "To test, send 'status' to your bot."
