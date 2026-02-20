#!/bin/bash
# === KrakenAI: Add trailing stop / profit lock ===
# Run: bash ~/fix_trailing.sh

set -e
cd ~/kraken-trader/backend

echo "📦 Backing up..."
cp main.py main.py.bak4
cp config.py config.py.bak4

# === PATCH 1: Add trailing stop settings to config.py ===
echo "🔧 Patching config.py..."

python3 << 'PYEOF'
with open("config.py", "r") as f:
    content = f.read()

# Add trailing stop settings after stale order timeout
old = "    # Preferred strategy"

new = """    # Trailing stop — lock in profits as trade moves in our favour
    trailing_breakeven_trigger: float = 2.0    # Move SL to entry when profit hits $2
    trailing_lock1_trigger: float = 3.5        # Move SL to lock $1.50 profit at $3.50
    trailing_lock1_amount: float = 1.5         # Lock this much profit at lock1
    trailing_lock2_trigger: float = 5.0        # Move SL to lock $3.00 profit at $5
    trailing_lock2_amount: float = 3.0         # Lock this much profit at lock2

    # Preferred strategy"""

content = content.replace(old, new, 1)

with open("config.py", "w") as f:
    f.write(content)

print("  ✅ config.py patched")
PYEOF

# === PATCH 2: Add trailing stop logic to main.py check_position_health ===
echo "🔧 Patching main.py..."

python3 << 'PYEOF'
with open("main.py", "r") as f:
    content = f.read()

# Add trailing stop check after PnL calculation, before auto-close conditions
old = """        # ── Auto-close conditions ──"""

new = """        # ── Trailing stop — lock in profits ──
        # Calculate the effective stop price based on current profit
        db_stop = position.get("stop_loss", 0)
        new_stop = db_stop  # default: don't move

        if direction == "long":
            if pnl >= RULES.trailing_lock2_trigger:
                # Lock $3 profit — SL at entry + lock2_amount equivalent
                new_stop = entry + (RULES.trailing_lock2_amount / size * entry) if size > 0 else db_stop
            elif pnl >= RULES.trailing_lock1_trigger:
                # Lock $1.50 profit
                new_stop = entry + (RULES.trailing_lock1_amount / size * entry) if size > 0 else db_stop
            elif pnl >= RULES.trailing_breakeven_trigger:
                # Move to breakeven
                new_stop = entry + 0.01  # just above entry
        elif direction == "short":
            if pnl >= RULES.trailing_lock2_trigger:
                new_stop = entry - (RULES.trailing_lock2_amount / (size * leverage) * entry) if size > 0 else db_stop
            elif pnl >= RULES.trailing_lock1_trigger:
                new_stop = entry - (RULES.trailing_lock1_amount / (size * leverage) * entry) if size > 0 else db_stop
            elif pnl >= RULES.trailing_breakeven_trigger:
                new_stop = entry - 0.01

        # Only move SL if it's tighter (more protective) than current
        sl_moved = False
        if direction == "long" and new_stop > db_stop and db_stop > 0:
            sl_moved = True
        elif direction == "short" and new_stop < db_stop and db_stop > 0:
            sl_moved = True
        elif db_stop == 0 and new_stop != db_stop:
            sl_moved = True

        if sl_moved:
            # Update SL in database
            try:
                with self.db._get_conn() as conn:
                    conn.execute(
                        "UPDATE positions SET stop_loss = ? WHERE id = ?",
                        (round(new_stop, 4), position["id"]))
                logger.info(f"TRAILING STOP: {pair} SL moved from ${db_stop:.4f} to ${new_stop:.4f} (PnL: ${pnl:.2f})")

                # Notify via Telegram
                try:
                    from telegram_bot import send_message
                    if pnl >= RULES.trailing_lock2_trigger:
                        msg = f"🔒 *Profit Locked*\\n{pair} SL → ${new_stop:.2f}\\nLocking ${RULES.trailing_lock2_amount:.0f} profit (current PnL: ${pnl:.2f})"
                    elif pnl >= RULES.trailing_lock1_trigger:
                        msg = f"🔒 *Profit Locked*\\n{pair} SL → ${new_stop:.2f}\\nLocking ${RULES.trailing_lock1_amount:.2f} profit (current PnL: ${pnl:.2f})"
                    else:
                        msg = f"🔓 *Breakeven Stop*\\n{pair} SL moved to ${new_stop:.2f}\\nTrade is now risk-free (PnL: ${pnl:.2f})"
                    send_message(msg)
                except Exception:
                    pass
            except Exception as e:
                logger.error(f"Failed to update trailing stop: {e}")

        # Check if current price has hit our trailing stop (for spot longs where Kraken doesn't enforce it)
        if direction == "long" and new_stop > 0 and current_price <= new_stop and pnl > 0:
            logger.warning(f"TRAILING STOP HIT: {pair} price ${current_price} <= SL ${new_stop}. Closing for profit.")
            self.executor.close_position(pair, reason="trailing_stop")
            try:
                from telegram_bot import send_message
                send_message(f"🟢 *Trailing Stop Hit*\\n{pair} closed at ${current_price:.2f}\\nPnL: ${pnl:.2f}")
            except Exception:
                pass
            return

        elif direction == "short" and new_stop > 0 and current_price >= new_stop and pnl > 0:
            logger.warning(f"TRAILING STOP HIT: {pair} price ${current_price} >= SL ${new_stop}. Closing for profit.")
            self.executor.close_position(pair, reason="trailing_stop")
            try:
                from telegram_bot import send_message
                send_message(f"🟢 *Trailing Stop Hit*\\n{pair} closed at ${current_price:.2f}\\nPnL: ${pnl:.2f}")
            except Exception:
                pass
            return

        # ── Auto-close conditions ──"""

content = content.replace(old, new, 1)

with open("main.py", "w") as f:
    f.write(content)

print("  ✅ main.py patched")
PYEOF

# === Verify syntax ===
echo ""
echo "🔍 Verifying..."
python3 -c "
import ast
ast.parse(open('config.py').read())
print('  ✅ config.py — syntax OK')
ast.parse(open('main.py').read())
print('  ✅ main.py — syntax OK')
"

# === Restart ===
echo ""
echo "🔄 Restarting service..."
sudo systemctl restart kraken-trader
sleep 3

if sudo systemctl is-active --quiet kraken-trader; then
    echo "✅ Service running!"
    sudo journalctl -u kraken-trader --no-pager -n 10
else
    echo "❌ Failed! Rolling back..."
    cp config.py.bak4 config.py
    cp main.py.bak4 main.py
    sudo systemctl restart kraken-trader
    echo "🔙 Rolled back"
fi

echo ""
echo "=== TRAILING STOP ACTIVE ==="
echo "How it works:"
echo "  +\$2.00 profit → SL moves to breakeven (risk-free trade)"
echo "  +\$3.50 profit → SL locks in \$1.50 profit"
echo "  +\$5.00 profit → SL locks in \$3.00 profit"
echo "  TP at \$6 still in place as the target"
echo ""
echo "You'll get Telegram notifications each time the SL moves."
echo "The bot checks every 60s and enforces it for spot longs."
echo "For shorts, Kraken's margin SL still applies as the hard floor."
