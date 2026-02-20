#!/usr/bin/env python3
"""
KrakenAI Trader — Order Flow Rewrite
Replaces the broken conditional-close approach with clean separate orders.

Run: python3 patch_executor.py
"""

import re
import ast
import sys
import shutil
from datetime import datetime

EXECUTOR_PATH = "/home/danliamcorris/kraken-trader/backend/kraken_executor.py"

# ── The new methods ──────────────────────────────────────────────────────────

NEW_PLACE_ORDER = '''
    def place_order(self, pair: str, direction: str, order_type: str,
                    volume: float, price: float = None,
                    leverage: int = None) -> Optional[str]:
        """
        Place a clean order on Kraken. No conditional closes attached.
        direction: 'buy' or 'sell'
        order_type: 'market', 'limit', or 'stop-loss'
        Returns order ID or None
        """
        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))

        data = {
            "pair": kraken_pair,
            "type": direction,
            "ordertype": order_type,
            "volume": str(round(volume, 8)),
        }

        if order_type == "limit" and price:
            data["price"] = str(round(price, 2))

        if order_type == "stop-loss" and price:
            data["price"] = str(round(price, 2))

        if leverage and leverage > 1:
            data["leverage"] = str(leverage)

        logger.info(f"Placing order: {data}")

        result = self._private_request("AddOrder", data)

        if result.get("error"):
            logger.error(f"Order placement failed: {result['error']}")
            return None

        order_ids = result.get("result", {}).get("txid", [])
        if order_ids:
            order_id = order_ids[0]
            logger.info(f"Order placed: {order_id}")
            return order_id

        return None
'''

NEW_PLACE_SHORT = '''
    def place_short(self, pair: str, entry_price: float, stop_loss: float,
                    take_profit: float, leverage: int = 10,
                    balance_usd: float = None,
                    entry_type: str = "limit") -> Optional[str]:
        """
        Place a short entry order. SL and TP are placed separately after fill.
        """
        if balance_usd is None:
            balance_usd = self.get_usd_balance()

        # Calculate volume (number of coins to sell)
        notional = balance_usd * leverage
        volume = notional / entry_price

        # Place clean entry — no conditional close
        order_id = self.place_order(
            pair=pair,
            direction="sell",
            order_type=entry_type,
            volume=volume,
            price=entry_price if entry_type == "limit" else None,
            leverage=leverage,
        )

        if order_id:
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
            )

            if entry_type == "market":
                # Market fill is immediate — place SL and TP now
                self._place_sl_and_tp(pair, "short", volume, stop_loss, take_profit, leverage)
                logger.info(f"Short market entry filled — SL ${stop_loss} and TP ${take_profit} placed")
            else:
                logger.info(f"Short limit {order_id} placed at ${entry_price}. SL/TP will be set after fill.")

        return order_id
'''

NEW_PLACE_LONG = '''
    def place_long(self, pair: str, entry_price: float, stop_loss: float,
                   take_profit: float, balance_usd: float = None,
                   entry_type: str = "limit") -> Optional[str]:
        """
        Place a long entry order. SL and TP are placed separately after fill.
        """
        if balance_usd is None:
            balance_usd = self.get_usd_balance()

        volume = balance_usd / entry_price

        # Place clean entry — no conditional close
        order_id = self.place_order(
            pair=pair,
            direction="buy",
            order_type=entry_type,
            volume=volume,
            price=entry_price if entry_type == "limit" else None,
            leverage=1,
        )

        if order_id:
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

            if entry_type == "market":
                self._place_sl_and_tp(pair, "long", volume, stop_loss, take_profit, 1)
                logger.info(f"Long market entry filled — SL ${stop_loss} and TP ${take_profit} placed")
            else:
                logger.info(f"Long limit {order_id} placed at ${entry_price}. SL/TP will be set after fill.")

        return order_id
'''

NEW_PLACE_SL_AND_TP = '''
    def _place_sl_and_tp(self, pair: str, direction: str, volume: float,
                         stop_loss: float, take_profit: float,
                         leverage: int = 1):
        """
        Place SL and TP as two separate orders after entry fills.
        For shorts: SL = buy stop-loss, TP = buy limit
        For longs: SL = sell stop-loss, TP = sell limit
        """
        if direction == "short":
            sl_direction = "buy"
            tp_direction = "buy"
        else:
            sl_direction = "sell"
            tp_direction = "sell"

        # Place stop-loss order
        if stop_loss > 0:
            sl_id = self.place_order(
                pair=pair,
                direction=sl_direction,
                order_type="stop-loss",
                volume=volume,
                price=stop_loss,
                leverage=leverage if leverage > 1 else None,
            )
            if sl_id:
                logger.info(f"SL {sl_direction} placed: {sl_id} at ${stop_loss}")
            else:
                logger.error(f"FAILED to place SL at ${stop_loss}!")

        # Place take-profit order (limit)
        if take_profit > 0:
            tp_id = self.place_order(
                pair=pair,
                direction=tp_direction,
                order_type="limit",
                volume=volume,
                price=take_profit,
                leverage=leverage if leverage > 1 else None,
            )
            if tp_id:
                logger.info(f"TP {tp_direction} placed: {tp_id} at ${take_profit}")
            else:
                logger.error(f"FAILED to place TP at ${take_profit}!")
'''

NEW_SYNC = '''
    def sync_position_with_kraken(self) -> dict:
        """
        Sync database position with actual Kraken state.
        Handles: pending fill/cancel, SL/TP placement, position close detection.
        """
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

                # Place SL and TP as separate orders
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

                    self._place_sl_and_tp(pair, direction, volume, sl, tp, lev)
                    logger.info(f"SYNC: SL ${sl} and TP ${tp} placed for {pair} {direction}")

                return {"action": "filled", "details": f"{pair} filled, SL ${sl} + TP ${tp} placed"}

            elif kraken_status == "canceled":
                self.db.close_position(pos_id, 0, 0, "order_cancelled")
                logger.info(f"SYNC: {pair} order was cancelled — cleaned up DB")
                return {"action": "cancelled", "details": f"{pair} order was cancelled on Kraken"}

            elif kraken_status == "expired":
                self.db.close_position(pos_id, 0, 0, "order_expired")
                logger.info(f"SYNC: {pair} order expired — cleaned up DB")
                return {"action": "expired", "details": f"{pair} order expired"}

            return {"action": "none", "details": f"{pair} order still pending on Kraken"}

        # ── OPEN positions: check if closed on Kraken ──
        if pos_status == "open":
            position_gone = False

            if direction == "short":
                # Check if short position still exists
                positions = self.get_open_positions()
                kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))
                found = False
                for pos in positions:
                    pos_pair = pos.get("pair", "")
                    if kraken_pair in pos_pair or pos_pair in kraken_pair:
                        found = True
                        break
                position_gone = not found

            elif direction == "long":
                # Check if we still hold the coins
                base_asset = pair.split("/")[0]
                balance = self.get_balance()
                coin_balance = 0
                for key in [base_asset, f"X{base_asset}", f"XX{base_asset}"]:
                    if key in balance:
                        coin_balance = float(balance[key])
                        break
                position_gone = coin_balance < 0.0001

            if position_gone:
                # Position closed on Kraken — cancel any remaining SL/TP orders
                self._cancel_pair_orders(pair)

                # Calculate PnL
                ticker = self.get_ticker(pair)
                close_price = ticker["last"] if ticker else 0

                entry = db_pos["entry_price"]
                lev = db_pos["leverage"]
                size = db_pos["size_usd"]
                sl = db_pos.get("stop_loss", 0)
                tp = db_pos.get("take_profit", 0)

                if direction == "short":
                    pnl = (entry - close_price) / entry * size * lev if entry > 0 else 0
                else:
                    pnl = (close_price - entry) / entry * size * lev if entry > 0 else 0

                # Determine likely close reason
                reason = "position_closed_on_kraken"
                if direction == "short":
                    if sl and close_price >= sl * 0.998:
                        reason = "stop_loss_triggered"
                        close_price = sl
                        pnl = (entry - sl) / entry * size * lev
                    elif tp and close_price <= tp * 1.002:
                        reason = "take_profit_hit"
                        close_price = tp
                        pnl = (entry - tp) / entry * size * lev
                elif direction == "long":
                    if sl and close_price <= sl * 1.002:
                        reason = "stop_loss_triggered"
                        close_price = sl
                        pnl = (sl - entry) / entry * size * lev
                    elif tp and close_price >= tp * 0.998:
                        reason = "take_profit_hit"
                        close_price = tp
                        pnl = (tp - entry) / entry * size * lev

                self.db.close_position(pos_id, close_price, round(pnl, 2), reason)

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

                logger.warning(f"SYNC: {pair} {direction} {reason}! PnL: ${pnl:.2f}")
                return {"action": reason, "details": f"{pair} {direction} {reason}. PnL: ${pnl:.2f}"}

            return {"action": "none", "details": f"{pair} {direction} still active"}

        return {"action": "none", "details": "No sync needed"}
'''

NEW_CANCEL_PAIR_ORDERS = '''
    def _cancel_pair_orders(self, pair: str):
        """Cancel all open orders for a specific pair (cleanup after SL/TP triggers)"""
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

NEW_EXECUTE_DECISION = '''
    def execute_decision(self, decision: Dict, balance_usd: float = None) -> bool:
        """
        Execute a validated Claude decision.
        Blocks longs unless confidence >= 0.85.
        Returns True if execution was successful.
        """
        action = decision.get("action", "")

        if action == "no_trade" or action == "hold":
            logger.info(f"Claude says: {action} — {decision.get('reasoning', '')}")
            return True

        if action == "close_position":
            pair = decision.get("pair", "")
            return self.close_position(pair, reason="claude_decision")

        if action == "cancel_order":
            return self.cancel_all_orders() > 0

        # Block longs unless very high confidence
        if action == "place_long":
            confidence = decision.get("confidence", 0)
            if confidence < 0.85:
                logger.info(f"Long blocked: confidence {confidence} < 0.85 threshold. Shorts preferred.")
                return True  # Not an error, just skipped

        if balance_usd is None:
            balance_usd = self.get_usd_balance()

        pair = decision.get("pair", "")
        entry = decision.get("entry_price", 0)
        sl = decision.get("stop_loss", 0)
        tp = decision.get("take_profit", 0)
        leverage = decision.get("leverage", 1)
        entry_type = decision.get("entry_type", "limit")

        if action == "place_short":
            order_id = self.place_short(
                pair=pair, entry_price=entry, stop_loss=sl,
                take_profit=tp, leverage=leverage,
                balance_usd=balance_usd, entry_type=entry_type
            )
            return order_id is not None

        elif action == "place_long":
            order_id = self.place_long(
                pair=pair, entry_price=entry, stop_loss=sl,
                take_profit=tp, balance_usd=balance_usd,
                entry_type=entry_type
            )
            return order_id is not None

        logger.warning(f"Unknown action: {action}")
        return False
'''


def apply_patch():
    # Backup
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = f"{EXECUTOR_PATH}.{timestamp}.bak"
    shutil.copy2(EXECUTOR_PATH, backup_path)
    print(f"Backup: {backup_path}")

    with open(EXECUTOR_PATH, 'r') as f:
        content = f.read()

    # ── Replace place_order ──
    # Match from "    def place_order(" to the next "    def " at same indent
    content = re.sub(
        r'    def place_order\(self.*?(?=\n    def )',
        NEW_PLACE_ORDER.strip() + '\n\n',
        content,
        count=1,
        flags=re.DOTALL
    )
    print("✓ Replaced place_order")

    # ── Replace place_short ──
    content = re.sub(
        r'    def place_short\(self.*?(?=\n    def )',
        NEW_PLACE_SHORT.strip() + '\n\n',
        content,
        count=1,
        flags=re.DOTALL
    )
    print("✓ Replaced place_short")

    # ── Remove check_and_place_tp_short ──
    content = re.sub(
        r'    def check_and_place_tp_short\(self.*?(?=\n    def )',
        '',
        content,
        count=1,
        flags=re.DOTALL
    )
    print("✓ Removed check_and_place_tp_short")

    # ── Replace place_long ──
    content = re.sub(
        r'    def place_long\(self.*?(?=\n    def )',
        NEW_PLACE_LONG.strip() + '\n\n',
        content,
        count=1,
        flags=re.DOTALL
    )
    print("✓ Replaced place_long")

    # ── Remove check_and_place_tp ──
    content = re.sub(
        r'    def check_and_place_tp\(self.*?(?=\n    def )',
        '',
        content,
        count=1,
        flags=re.DOTALL
    )
    print("✓ Removed check_and_place_tp")

    # ── Remove old _place_take_profit ──
    content = re.sub(
        r'    def _place_take_profit\(self.*?(?=\n    def )',
        '',
        content,
        count=1,
        flags=re.DOTALL
    )
    print("✓ Removed old _place_take_profit")

    # ── Replace sync_position_with_kraken ──
    content = re.sub(
        r'    def sync_position_with_kraken\(self.*?(?=\n    def )',
        NEW_SYNC.strip() + '\n\n' + NEW_CANCEL_PAIR_ORDERS.strip() + '\n\n',
        content,
        count=1,
        flags=re.DOTALL
    )
    print("✓ Replaced sync_position_with_kraken + added _cancel_pair_orders")

    # ── Replace execute_decision ──
    content = re.sub(
        r'    def execute_decision\(self.*?(?=\n(?:    def |\nclass |\Z))',
        NEW_EXECUTE_DECISION.strip() + '\n',
        content,
        count=1,
        flags=re.DOTALL
    )
    print("✓ Replaced execute_decision (longs blocked under 0.85 confidence)")

    # ── Add _place_sl_and_tp before place_short ──
    content = content.replace(
        NEW_PLACE_SHORT.strip(),
        NEW_PLACE_SL_AND_TP.strip() + '\n\n' + NEW_PLACE_SHORT.strip()
    )
    print("✓ Added _place_sl_and_tp method")

    # ── Clean up any double blank lines ──
    while '\n\n\n\n' in content:
        content = content.replace('\n\n\n\n', '\n\n\n')

    # ── Syntax check ──
    try:
        ast.parse(content)
        print("✓ Syntax check passed")
    except SyntaxError as e:
        print(f"✗ SYNTAX ERROR: {e}")
        print(f"Restoring from backup...")
        shutil.copy2(backup_path, EXECUTOR_PATH)
        sys.exit(1)

    # ── Write ──
    with open(EXECUTOR_PATH, 'w') as f:
        f.write(content)

    print(f"\n✓ Patch applied successfully to kraken_executor.py")
    print(f"  - Clean order flow (no conditional closes)")
    print(f"  - SL + TP placed as separate orders after fill")
    print(f"  - Remaining orders cancelled when position closes")
    print(f"  - Longs blocked unless confidence >= 0.85")


if __name__ == "__main__":
    apply_patch()
