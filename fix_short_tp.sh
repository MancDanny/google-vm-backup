#!/bin/bash
set -e
cd ~/kraken-trader/backend

echo "📦 Backing up..."
cp kraken_executor.py kraken_executor.py.bak5

echo "🔧 Patching short TP..."

python3 << 'PYEOF'
with open("kraken_executor.py", "r") as f:
    content = f.read()

old = """            # Place take profit order separately
            self._place_take_profit(pair, "buy", volume, take_profit)

        return order_id

    def place_long"""

new = """            # TP placed after entry fills (for limits) or immediately (for market)
            if entry_type == "market":
                self._place_take_profit(pair, "buy", volume, take_profit)
                logger.info(f"Short market fill — TP buy placed at ${take_profit}")
            else:
                logger.info(f"Short limit order {order_id} placed (PENDING). TP ${take_profit} will be set after fill.")

        return order_id

    def check_and_place_tp_short(self, pair: str, order_id: str, volume: float, take_profit: float) -> bool:
        \"\"\"Check if a short sell order has filled and place the TP buy if so.\"\"\"
        open_orders = self._private_request("OpenOrders", {})
        if not open_orders.get("error"):
            for oid, o in open_orders.get("result", {}).get("open", {}).items():
                desc = o.get("descr", {})
                if desc.get("type") == "buy" and str(round(take_profit, 2)) in str(desc.get("price", "")):
                    return True  # TP already placed

        result = self._private_request("QueryOrders", {"txid": order_id, "trades": True})
        if result.get("error"):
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
print("  ✅ kraken_executor.py patched")
PYEOF

# Now hook short TP check into sync
python3 << 'PYEOF'
with open("kraken_executor.py", "r") as f:
    content = f.read()

# In sync_position_with_kraken, after pending order check for "closed" status,
# add TP placement for shorts
old = """            if kraken_status == "closed":
                # Order filled! Mark as open
                self.db.update_position_status(pos_id, "open")
                logger.info(f"SYNC: {pair} order filled — position now OPEN")
                return {"action": "filled", "details": f"{pair} limit order filled, position now open"}"""

new = """            if kraken_status == "closed":
                # Order filled! Mark as open
                self.db.update_position_status(pos_id, "open")
                logger.info(f"SYNC: {pair} order filled — position now OPEN")

                # Place TP order now that entry filled
                tp = db_pos.get("take_profit", 0)
                entry_price = db_pos.get("entry_price", 0)
                size = db_pos.get("size_usd", 0)
                lev = db_pos.get("leverage", 1)

                if tp > 0 and entry_price > 0 and size > 0:
                    if direction == "short":
                        volume = (size * lev) / entry_price
                        tp_id = self._place_take_profit(pair, "buy", volume, tp)
                        if tp_id:
                            logger.info(f"SYNC: TP buy placed at ${tp} for {pair} short")
                    elif direction == "long":
                        volume = size / entry_price
                        tp_id = self._place_take_profit(pair, "sell", volume, tp)
                        if tp_id:
                            logger.info(f"SYNC: TP sell placed at ${tp} for {pair} long")

                return {"action": "filled", "details": f"{pair} limit order filled, position now open, TP placed at ${tp}"}"""

content = content.replace(old, new, 1)

with open("kraken_executor.py", "w") as f:
    f.write(content)
print("  ✅ TP sync patched")
PYEOF

echo ""
echo "🔍 Verifying..."
python3 -c "
import ast
ast.parse(open('kraken_executor.py').read())
print('  ✅ syntax OK')
"

echo "🔄 Restarting..."
sudo systemctl restart kraken-trader
sleep 3

if sudo systemctl is-active --quiet kraken-trader; then
    echo "✅ Service running!"
else
    echo "❌ Failed! Rolling back..."
    cp kraken_executor.py.bak5 kraken_executor.py
    sudo systemctl restart kraken-trader
    echo "🔙 Rolled back"
fi

echo ""
echo "=== DONE ==="
echo "Shorts now wait for entry fill before placing TP (like longs)"
echo "Position sync also places TP when it detects a fill"
