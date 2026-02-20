#!/bin/bash
# === KrakenAI Trader: Fix position vs pending order bug ===
# Run: bash /tmp/fix_positions.sh

set -e
cd ~/kraken-trader/backend

echo "📦 Backing up files..."
cp kraken_executor.py kraken_executor.py.bak
cp database.py database.py.bak

# === PATCH 1: Add update_position_status to database.py ===
echo "🔧 Patching database.py..."

python3 << 'PYEOF'
with open("database.py", "r") as f:
    content = f.read()

# 1a. Change open_position to accept status parameter (default 'pending' for limits)
old = """    def open_position(self, pair: str, direction: str, entry_price: float,
                      stop_loss: float, take_profit: float, leverage: int,
                      size_usd: float, kraken_order_id: str = None,
                      exit_before: str = None) -> int:
        with self._get_conn() as conn:
            cursor = conn.execute(\"\"\"
                INSERT INTO positions (pair, direction, entry_price, stop_loss,
                    take_profit, leverage, size_usd, status, opened_at,
                    kraken_order_id, exit_before)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)
            \"\"\", (pair, direction, entry_price, stop_loss, take_profit,
                  leverage, size_usd,
                  datetime.now(timezone.utc).isoformat(),
                  kraken_order_id, exit_before))
            return cursor.lastrowid"""

new = """    def open_position(self, pair: str, direction: str, entry_price: float,
                      stop_loss: float, take_profit: float, leverage: int,
                      size_usd: float, kraken_order_id: str = None,
                      exit_before: str = None, status: str = "open") -> int:
        with self._get_conn() as conn:
            cursor = conn.execute(\"\"\"
                INSERT INTO positions (pair, direction, entry_price, stop_loss,
                    take_profit, leverage, size_usd, status, opened_at,
                    kraken_order_id, exit_before)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            \"\"\", (pair, direction, entry_price, stop_loss, take_profit,
                  leverage, size_usd, status,
                  datetime.now(timezone.utc).isoformat(),
                  kraken_order_id, exit_before))
            return cursor.lastrowid"""

content = content.replace(old, new, 1)

# 1b. Make get_open_position return both 'open' and 'pending'
old2 = """    def get_open_position(self) -> Optional[Dict]:
        with self._get_conn() as conn:
            row = conn.execute(\"\"\"
                SELECT * FROM positions WHERE status = 'open'
                ORDER BY opened_at DESC LIMIT 1
            \"\"\").fetchone()
        return dict(row) if row else None"""

new2 = """    def get_open_position(self) -> Optional[Dict]:
        with self._get_conn() as conn:
            row = conn.execute(\"\"\"
                SELECT * FROM positions WHERE status IN ('open', 'pending')
                ORDER BY opened_at DESC LIMIT 1
            \"\"\").fetchone()
        return dict(row) if row else None"""

content = content.replace(old2, new2, 1)

# 1c. Add update_position_status method after get_open_position
old3 = """    def get_all_positions(self, limit: int = 50) -> List[Dict]:"""

new3 = """    def update_position_status(self, position_id: int, status: str):
        \"\"\"Update position status (pending -> open, open -> closed, etc.)\"\"\"
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE positions SET status = ? WHERE id = ?",
                (status, position_id))
        logger.info(f"Position {position_id} status -> {status}")

    def get_all_positions(self, limit: int = 50) -> List[Dict]:"""

content = content.replace(old3, new3, 1)

with open("database.py", "w") as f:
    f.write(content)

print("  ✅ database.py patched")
PYEOF

# === PATCH 2: Fix kraken_executor.py ===
echo "🔧 Patching kraken_executor.py..."

python3 << 'PYEOF'
with open("kraken_executor.py", "r") as f:
    content = f.read()

# 2a. Add get_order_status and is_order_filled methods
old_market = "    # ── Market Data ────────────────────────────────────────"

new_market = """    def get_order_status(self, order_id: str) -> str:
        \"\"\"Check if an order is pending, filled (closed), or cancelled\"\"\"
        result = self._private_request("QueryOrders", {"txid": order_id})
        if result.get("error"):
            return "unknown"
        order_info = result.get("result", {}).get(order_id, {})
        return order_info.get("status", "unknown")

    def is_order_filled(self, order_id: str) -> bool:
        \"\"\"Check if a specific order has been filled\"\"\"
        return self.get_order_status(order_id) == "closed"

    # ── Market Data ────────────────────────────────────────"""

content = content.replace(old_market, new_market, 1)

# 2b. Update place_long to set status='pending' for limit orders
old_place_long_db = """        if order_id:
            self.db.open_position(
                pair=pair,
                direction="long",
                entry_price=entry_price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                leverage=1,
                size_usd=balance_usd,
                kraken_order_id=order_id,
            )

            # TP placed after buy fills (see check_and_place_tp)
            logger.info(f"Buy order {order_id} placed. TP ${take_profit} will be set after fill.")

        return order_id"""

new_place_long_db = """        if order_id:
            pos_status = "pending" if entry_type == "limit" else "open"
            self.db.open_position(
                pair=pair,
                direction="long",
                entry_price=entry_price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                leverage=1,
                size_usd=balance_usd,
                kraken_order_id=order_id,
                status=pos_status,
            )

            if entry_type == "limit":
                logger.info(f"Buy order {order_id} placed (PENDING). TP ${take_profit} will be set after fill.")
            else:
                logger.info(f"Market buy {order_id} filled. TP ${take_profit} queued.")

        return order_id"""

content = content.replace(old_place_long_db, new_place_long_db, 1)

# 2c. Update check_and_place_tp to mark position as open when filled
old_tp = """        if status == "closed":
            logger.info(f"Buy {order_id} filled. Placing TP sell at ${take_profit}")
            tp_id = self._place_take_profit(pair, "sell", volume, take_profit)
            return tp_id is not None"""

new_tp = """        if status == "closed":
            logger.info(f"Buy {order_id} filled. Placing TP sell at ${take_profit}")
            # Mark position as open (was pending while limit order waited)
            db_pos = self.db.get_open_position()
            if db_pos and db_pos.get("status") == "pending":
                self.db.update_position_status(db_pos["id"], "open")
                logger.info(f"Position {db_pos['id']} marked as OPEN (filled)")
            tp_id = self._place_take_profit(pair, "sell", volume, take_profit)
            return tp_id is not None"""

content = content.replace(old_tp, new_tp, 1)

# 2d. Replace close_position to handle spot longs and pending orders
old_close = """    def close_position(self, pair: str, reason: str = "manual") -> bool:
        \"\"\"Close an open position at market price\"\"\"
        positions = self.get_open_positions()
        if not positions:
            logger.warning("No open positions to close")
            return False

        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))

        for pos in positions:
            pos_pair = pos.get("pair", "")
            if kraken_pair in pos_pair or pos_pair in kraken_pair:
                vol = float(pos.get("vol", 0))
                pos_type = pos.get("type", "")

                # Close by placing opposite order
                close_direction = "buy" if pos_type == "sell" else "sell"
                leverage = int(float(pos.get("leverage", 1)))

                order_id = self.place_order(
                    pair=pair,
                    direction=close_direction,
                    order_type="market",
                    volume=vol,
                    leverage=leverage,
                )

                if order_id:
                    # Get close price
                    ticker = self.get_ticker(pair)
                    close_price = ticker["last"] if ticker else 0

                    # Update database
                    db_pos = self.db.get_open_position()
                    if db_pos:
                        entry = db_pos["entry_price"]
                        direction = db_pos["direction"]
                        lev = db_pos["leverage"]
                        size = db_pos["size_usd"]

                        if direction == "short":
                            pnl = (entry - close_price) / entry * size * lev
                        else:
                            pnl = (close_price - entry) / entry * size * lev

                        self.db.close_position(
                            db_pos["id"], close_price, round(pnl, 2), reason)

                        # Log trade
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

                        # Update daily P&L
                        self.db.update_daily_pnl(round(pnl, 2), pnl > 0)

                    logger.info(f"Position closed: {order_id}, reason: {reason}")
                    return True

        return False"""

new_close = """    def close_position(self, pair: str, reason: str = "manual") -> bool:
        \"\"\"Close an open position at market price.
        Handles margin shorts (via OpenPositions) and spot longs (via balance).
        Also handles pending (unfilled) orders by cancelling them.
        \"\"\"
        db_pos = self.db.get_open_position()
        if not db_pos:
            logger.warning("No open position in database to close")
            return False

        if db_pos["pair"] != pair:
            logger.warning(f"DB position is {db_pos['pair']} but asked to close {pair}")
            return False

        direction = db_pos["direction"]
        pos_status = db_pos.get("status", "open")
        kraken_order_id = db_pos.get("kraken_order_id", "")
        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))
        order_id = None

        # Handle pending (unfilled) orders — just cancel them
        if pos_status == "pending":
            if kraken_order_id:
                kraken_status = self.get_order_status(kraken_order_id)
                if kraken_status in ("open", "pending"):
                    logger.info(f"Cancelling unfilled order {kraken_order_id}")
                    self.cancel_order(kraken_order_id)
                    self.db.close_position(db_pos["id"], 0, 0, "cancelled_unfilled")
                    logger.info(f"Pending position cancelled, reason: {reason}")
                    return True
                elif kraken_status == "closed":
                    # Order filled between checks — update status and proceed
                    logger.info(f"Order {kraken_order_id} actually filled! Updating status.")
                    self.db.update_position_status(db_pos["id"], "open")
                    pos_status = "open"
                else:
                    # Unknown/cancelled — clean up DB
                    self.db.close_position(db_pos["id"], 0, 0, "order_gone")
                    return True
            else:
                self.db.close_position(db_pos["id"], 0, 0, "cancelled_no_order_id")
                return True

        # Handle filled positions
        if direction == "short":
            # Margin short — use OpenPositions to find and close
            positions = self.get_open_positions()
            for pos in positions:
                pos_pair = pos.get("pair", "")
                if kraken_pair in pos_pair or pos_pair in kraken_pair:
                    vol = float(pos.get("vol", 0))
                    leverage = int(float(pos.get("leverage", 1)))
                    order_id = self.place_order(
                        pair=pair, direction="buy",
                        order_type="market", volume=vol,
                        leverage=leverage,
                    )
                    break
            if not order_id:
                logger.warning("No matching Kraken margin position found for short")
                return False
        else:
            # Spot long — sell coins from balance
            base_asset = pair.split("/")[0]  # e.g. "XRP" from "XRP/USD"
            balance = self.get_balance()
            vol = 0
            for key in [base_asset, f"X{base_asset}", f"XX{base_asset}"]:
                if key in balance:
                    vol = float(balance[key])
                    break

            if vol <= 0:
                logger.warning(f"No {base_asset} balance found to sell")
                # Check if order was actually cancelled/never filled
                if kraken_order_id:
                    ks = self.get_order_status(kraken_order_id)
                    if ks != "closed":
                        self.db.close_position(db_pos["id"], 0, 0, "no_fill_no_balance")
                        return True
                return False

            order_id = self.place_order(
                pair=pair, direction="sell",
                order_type="market", volume=vol,
            )

        if order_id:
            ticker = self.get_ticker(pair)
            close_price = ticker["last"] if ticker else 0

            entry = db_pos["entry_price"]
            lev = db_pos["leverage"]
            size = db_pos["size_usd"]

            if direction == "short":
                pnl = (entry - close_price) / entry * size * lev
            else:
                pnl = (close_price - entry) / entry * size * lev

            self.db.close_position(
                db_pos["id"], close_price, round(pnl, 2), reason)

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

            logger.info(f"Position closed at ${close_price:.2f}, PnL: ${pnl:.2f}, reason: {reason}")
            return True

        logger.error("Failed to place close order")
        return False"""

content = content.replace(old_close, new_close, 1)

# 2e. Also update place_short to mark as pending for limit orders
old_short_db = """        if order_id:
            # Log position to database
            self.db.open_position(
                pair=pair,
                direction="short",
                entry_price=entry_price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                leverage=leverage,
                size_usd=balance_usd,
                kraken_order_id=order_id,
            )"""

new_short_db = """        if order_id:
            pos_status = "pending" if entry_type == "limit" else "open"
            self.db.open_position(
                pair=pair,
                direction="short",
                entry_price=entry_price,
                stop_loss=stop_loss,
                take_profit=take_profit,
                leverage=leverage,
                size_usd=balance_usd,
                kraken_order_id=order_id,
                status=pos_status,
            )"""

content = content.replace(old_short_db, new_short_db, 1)

with open("kraken_executor.py", "w") as f:
    f.write(content)

print("  ✅ kraken_executor.py patched")
PYEOF

# === Verify patches applied ===
echo ""
echo "🔍 Verifying patches..."
python3 -c "
import ast
ast.parse(open('kraken_executor.py').read())
print('  ✅ kraken_executor.py — syntax OK')
ast.parse(open('database.py').read())
print('  ✅ database.py — syntax OK')
"

# === Restart service ===
echo ""
echo "🔄 Restarting kraken-trader service..."
sudo systemctl restart kraken-trader
sleep 3

# Check if running
if sudo systemctl is-active --quiet kraken-trader; then
    echo "✅ Service is running!"
    echo ""
    echo "📋 Recent logs:"
    sudo journalctl -u kraken-trader --no-pager -n 10
else
    echo "❌ Service failed to start! Rolling back..."
    cp kraken_executor.py.bak kraken_executor.py
    cp database.py.bak database.py
    sudo systemctl restart kraken-trader
    echo "🔙 Rolled back to backups"
    echo "Check logs: sudo journalctl -u kraken-trader --no-pager -n 30"
fi

echo ""
echo "=== DONE ==="
echo "Changes:"
echo "  1. Limit orders now tracked as 'pending' until filled"
echo "  2. close_position handles spot longs (sells coins from balance)"
echo "  3. close_position cancels unfilled pending orders instead of erroring"
echo "  4. check_and_place_tp marks position as 'open' when buy fills"
echo "  5. Shorts also tracked as 'pending' for limit entries"
echo ""
echo "Backups saved as .bak files"
