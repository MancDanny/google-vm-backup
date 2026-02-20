#!/bin/bash
# === KrakenAI Trader: Add position sync + trade notifications ===
# Run: bash ~/fix_sync.sh

set -e
cd ~/kraken-trader/backend

echo "📦 Backing up files..."
cp kraken_executor.py kraken_executor.py.bak2
cp main.py main.py.bak2

# === PATCH 1: Add sync_position_with_kraken to kraken_executor.py ===
echo "🔧 Patching kraken_executor.py..."

python3 << 'PYEOF'
with open("kraken_executor.py", "r") as f:
    content = f.read()

# Add sync method before the cancel_order method
old = """    def cancel_order(self, order_id: str) -> bool:"""

new = """    def sync_position_with_kraken(self) -> dict:
        \"\"\"
        Sync database position with actual Kraken state.
        Returns dict with action taken: {action: str, details: str}
        \"\"\"
        db_pos = self.db.get_open_position()
        if not db_pos:
            return {"action": "none", "details": "No position in DB"}

        pair = db_pos["pair"]
        direction = db_pos["direction"]
        pos_status = db_pos.get("status", "open")
        kraken_order_id = db_pos.get("kraken_order_id", "")
        pos_id = db_pos["id"]

        # ── PENDING orders: check if filled or cancelled ──
        if pos_status == "pending" and kraken_order_id:
            kraken_status = self.get_order_status(kraken_order_id)

            if kraken_status == "closed":
                # Order filled! Mark as open
                self.db.update_position_status(pos_id, "open")
                logger.info(f"SYNC: {pair} order filled — position now OPEN")
                return {"action": "filled", "details": f"{pair} limit order filled, position now open"}

            elif kraken_status == "canceled":
                # Order was cancelled (by user or Kraken)
                self.db.close_position(pos_id, 0, 0, "order_cancelled")
                logger.info(f"SYNC: {pair} order was cancelled — cleaned up DB")
                return {"action": "cancelled", "details": f"{pair} order was cancelled on Kraken"}

            elif kraken_status == "expired":
                self.db.close_position(pos_id, 0, 0, "order_expired")
                logger.info(f"SYNC: {pair} order expired — cleaned up DB")
                return {"action": "expired", "details": f"{pair} order expired"}

            # Still open/pending — no action needed
            return {"action": "none", "details": f"{pair} order still pending on Kraken"}

        # ── OPEN positions: check if stop loss triggered ──
        if pos_status == "open":

            if direction == "long":
                # For spot longs, check if we still hold the coins
                base_asset = pair.split("/")[0]
                balance = self.get_balance()
                coin_balance = 0
                for key in [base_asset, f"X{base_asset}", f"XX{base_asset}"]:
                    if key in balance:
                        coin_balance = float(balance[key])
                        break

                # If no coins and no pending sell orders for this pair, SL was hit
                if coin_balance < 0.0001:  # effectively zero
                    # Check if there's a TP sell order still open
                    open_orders = self.get_open_orders()
                    has_tp_order = False
                    for order in open_orders:
                        descr = order.get("descr", {})
                        if descr.get("type") == "sell" and pair.replace("/", "") in str(order.get("descr", {}).get("pair", "")):
                            has_tp_order = True
                            break

                    if not has_tp_order:
                        # No coins, no TP order — SL must have triggered
                        ticker = self.get_ticker(pair)
                        close_price = ticker["last"] if ticker else db_pos.get("stop_loss", 0)

                        entry = db_pos["entry_price"]
                        size = db_pos["size_usd"]
                        pnl = (close_price - entry) / entry * size if entry > 0 else 0

                        # Use stop_loss as close price if current price is far from SL
                        sl = db_pos.get("stop_loss", 0)
                        if sl and abs(close_price - sl) > abs(close_price - entry) * 0.5:
                            close_price = sl
                            pnl = (sl - entry) / entry * size if entry > 0 else 0

                        self.db.close_position(pos_id, close_price, round(pnl, 2), "stop_loss_triggered")

                        from datetime import datetime, timezone
                        opened_at = db_pos["opened_at"]
                        closed_at = datetime.now(timezone.utc).isoformat()
                        opened_dt = datetime.fromisoformat(opened_at)
                        closed_dt = datetime.fromisoformat(closed_at)
                        duration = (closed_dt - opened_dt).total_seconds() / 60

                        self.db.log_trade(
                            pair=pair, direction=direction,
                            entry_price=entry, close_price=close_price,
                            leverage=1, size_usd=size,
                            pnl=round(pnl, 2), fees=0,
                            opened_at=opened_at, closed_at=closed_at,
                            duration_minutes=round(duration, 1),
                            close_reason="stop_loss_triggered",
                        )
                        self.db.update_daily_pnl(round(pnl, 2), pnl > 0)

                        logger.warning(f"SYNC: {pair} long SL triggered! Closed at ${close_price:.2f}, PnL: ${pnl:.2f}")
                        return {"action": "sl_triggered", "details": f"{pair} stop loss hit. Closed at ${close_price:.2f}, PnL: ${pnl:.2f}"}

                return {"action": "none", "details": f"{pair} long position still active ({coin_balance:.6f} coins held)"}

            elif direction == "short":
                # For margin shorts, check if position still exists on Kraken
                positions = self.get_open_positions()
                kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))
                found = False
                for pos in positions:
                    pos_pair = pos.get("pair", "")
                    if kraken_pair in pos_pair or pos_pair in kraken_pair:
                        found = True
                        break

                if not found:
                    # Short position gone — SL or TP triggered
                    ticker = self.get_ticker(pair)
                    close_price = ticker["last"] if ticker else 0

                    entry = db_pos["entry_price"]
                    lev = db_pos["leverage"]
                    size = db_pos["size_usd"]
                    sl = db_pos.get("stop_loss", 0)
                    tp = db_pos.get("take_profit", 0)

                    pnl = (entry - close_price) / entry * size * lev if entry > 0 else 0

                    # Determine if it was SL or TP
                    reason = "position_closed_on_kraken"
                    if sl and close_price >= sl:
                        reason = "stop_loss_triggered"
                        close_price = sl
                        pnl = (entry - sl) / entry * size * lev
                    elif tp and close_price <= tp:
                        reason = "take_profit_hit"
                        close_price = tp
                        pnl = (entry - tp) / entry * size * lev

                    self.db.close_position(pos_id, close_price, round(pnl, 2), reason)

                    from datetime import datetime, timezone
                    opened_at = db_pos["opened_at"]
                    closed_at = datetime.now(timezone.utc).isoformat()
                    opened_dt = datetime.fromisoformat(opened_at)
                    closed_dt = datetime.fromisoformat(closed_at)
                    duration = (closed_dt - opened_dt).total_seconds() / 60

                    self.db.log_trade(
                        pair=pair, direction=direction,
                        entry_price=entry, close_price=close_price,
                        leverage=lev, size_usd=size,
                        pnl=round(pnl, 2), fees=0,
                        opened_at=opened_at, closed_at=closed_at,
                        duration_minutes=round(duration, 1),
                        close_reason=reason,
                    )
                    self.db.update_daily_pnl(round(pnl, 2), pnl > 0)

                    logger.warning(f"SYNC: {pair} short {reason}! Closed at ${close_price:.2f}, PnL: ${pnl:.2f}")
                    return {"action": reason, "details": f"{pair} short {reason}. PnL: ${pnl:.2f}"}

                return {"action": "none", "details": f"{pair} short position still active on Kraken"}

        return {"action": "none", "details": "No sync needed"}

    def cancel_order(self, order_id: str) -> bool:"""

content = content.replace(old, new, 1)

with open("kraken_executor.py", "w") as f:
    f.write(content)

print("  ✅ kraken_executor.py patched")
PYEOF

# === PATCH 2: Hook sync into main.py check_position_health ===
echo "🔧 Patching main.py..."

python3 << 'PYEOF'
with open("main.py", "r") as f:
    content = f.read()

# Add sync call at the start of check_position_health
old = """    def check_position_health(self):
        \"\"\"Check open position for time-based exit or emergency conditions\"\"\"
        position = self.db.get_open_position()
        if not position:
            return"""

new = """    def check_position_health(self):
        \"\"\"Check open position for time-based exit or emergency conditions\"\"\"
        # Sync DB with Kraken first
        sync_result = self.executor.sync_position_with_kraken()
        if sync_result["action"] != "none":
            logger.info(f"Position sync: {sync_result['details']}")
            # Send Telegram notification for important sync events
            try:
                from telegram_bot import send_message
                if sync_result["action"] in ("sl_triggered", "take_profit_hit", "filled", "cancelled", "expired", "position_closed_on_kraken"):
                    icon = "🔴" if "sl" in sync_result["action"] or "loss" in sync_result["action"] else "🟢" if "profit" in sync_result["action"] or "filled" in sync_result["action"] else "⚠️"
                    send_message(f"{icon} *Position Sync*\\n{sync_result['details']}")
            except Exception as e:
                logger.error(f"Telegram sync notification failed: {e}")

        position = self.db.get_open_position()
        if not position:
            return"""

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
ast.parse(open('kraken_executor.py').read())
print('  ✅ kraken_executor.py — syntax OK')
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
    echo ""
    sudo journalctl -u kraken-trader --no-pager -n 10
else
    echo "❌ Failed! Rolling back..."
    cp kraken_executor.py.bak2 kraken_executor.py
    cp main.py.bak2 main.py
    sudo systemctl restart kraken-trader
    echo "🔙 Rolled back"
fi

echo ""
echo "=== DONE ==="
echo "Position sync now runs every cycle. It will:"
echo "  1. Detect when pending limit orders fill or get cancelled"
echo "  2. Detect when stop losses trigger on longs (no coins left)"
echo "  3. Detect when margin short positions close on Kraken"
echo "  4. Send you a Telegram notification for each event"
echo "  5. Auto-update the database and log the trade"
