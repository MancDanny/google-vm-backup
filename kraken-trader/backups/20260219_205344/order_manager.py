"""
KrakenAI Trader — Order Manager
Monitors pending limit orders, detects missed fills,
and handles retry/escalation logic.

This solves the exact problem from our trading session:
limit orders missing by 1 cent and price running away.
"""

import time
import logging
from typing import Dict, Optional, List
from datetime import datetime, timezone
from dataclasses import dataclass, field

from config import RULES
from database import Database
from kraken_executor import KrakenExecutor

logger = logging.getLogger(__name__)


@dataclass
class PendingOrder:
    """Tracks a pending limit order with retry logic"""
    pair: str
    direction: str               # "short" or "long"
    order_id: str
    entry_price: float
    stop_loss: float
    take_profit: float
    leverage: int
    size_usd: float
    entry_type: str              # "limit" or "market"
    created_at: float            # timestamp
    max_wait_seconds: int = 900  # 15 minutes default
    retry_count: int = 0
    max_retries: int = 3
    price_adjustment: float = 0.0  # How much we've adjusted
    original_entry: float = 0.0
    claude_confidence: float = 0.0
    exit_before: str = ""

    # Price tracking for missed fill detection
    price_high_since_placed: float = 0.0
    price_low_since_placed: float = 0.0
    price_moved_past_entry: bool = False
    price_moved_past_tp: bool = False


class OrderManager:
    def __init__(self, db: Database, executor: KrakenExecutor):
        self.db = db
        self.executor = executor
        self.pending_orders: Dict[str, PendingOrder] = {}  # order_id -> PendingOrder

    def track_order(self, order_id: str, pair: str, direction: str,
                    entry_price: float, stop_loss: float, take_profit: float,
                    leverage: int, size_usd: float, entry_type: str = "limit",
                    max_wait_seconds: int = 900, claude_confidence: float = 0.0,
                    exit_before: str = ""):
        """Start tracking a newly placed order"""
        self.pending_orders[order_id] = PendingOrder(
            pair=pair,
            direction=direction,
            order_id=order_id,
            entry_price=entry_price,
            stop_loss=stop_loss,
            take_profit=take_profit,
            leverage=leverage,
            size_usd=size_usd,
            entry_type=entry_type,
            created_at=time.time(),
            max_wait_seconds=max_wait_seconds,
            original_entry=entry_price,
            claude_confidence=claude_confidence,
            exit_before=exit_before,
        )
        logger.info(
            f"Tracking {entry_type} order {order_id}: "
            f"{direction} {pair} @ ${entry_price}")

    def check_pending_orders(self, current_prices: Dict[str, float]) -> List[Dict]:
        """
        Check all pending orders against current prices.
        Returns list of actions to take.
        """
        actions = []
        orders_to_remove = []

        for order_id, order in self.pending_orders.items():
            current_price = current_prices.get(order.pair)
            if current_price is None:
                continue

            # Update price tracking
            if order.price_high_since_placed == 0:
                order.price_high_since_placed = current_price
                order.price_low_since_placed = current_price
            order.price_high_since_placed = max(
                order.price_high_since_placed, current_price)
            order.price_low_since_placed = min(
                order.price_low_since_placed, current_price)

            # Check if order was filled (no longer in open orders)
            if self._check_if_filled(order_id):
                logger.info(f"Order {order_id} has been filled!")
                orders_to_remove.append(order_id)
                continue

            elapsed = time.time() - order.created_at

            # ── Missed fill detection ────────────────────────

            # For SHORT: if price went above entry but is now falling away
            if order.direction == "short":
                if current_price > order.entry_price:
                    order.price_moved_past_entry = True

                # Price touched our level but didn't fill (missed by pennies)
                price_reached_within = abs(
                    order.price_high_since_placed - order.entry_price)
                if price_reached_within < order.entry_price * 0.001:  # Within 0.1%
                    if current_price < order.entry_price * 0.995:  # Moved 0.5% away
                        logger.warning(
                            f"MISSED SHORT FILL: Price reached "
                            f"${order.price_high_since_placed:.2f} "
                            f"(entry was ${order.entry_price:.2f}), "
                            f"now at ${current_price:.2f}")
                        actions.append(self._handle_missed_fill(order))
                        continue

                # Price ran straight to TP without filling us
                if current_price <= order.take_profit:
                    order.price_moved_past_tp = True
                    logger.warning(
                        f"Price reached TP ${order.take_profit} "
                        f"without filling entry. Cancelling order.")
                    actions.append({
                        "action": "cancel",
                        "order_id": order_id,
                        "reason": "price_reached_tp_without_fill"
                    })
                    orders_to_remove.append(order_id)
                    continue

            # For LONG: mirror logic
            elif order.direction == "long":
                if current_price < order.entry_price:
                    order.price_moved_past_entry = True

                price_reached_within = abs(
                    order.price_low_since_placed - order.entry_price)
                if price_reached_within < order.entry_price * 0.001:
                    if current_price > order.entry_price * 1.005:
                        logger.warning(
                            f"MISSED LONG FILL: Price reached "
                            f"${order.price_low_since_placed:.2f} "
                            f"(entry was ${order.entry_price:.2f}), "
                            f"now at ${current_price:.2f}")
                        actions.append(self._handle_missed_fill(order))
                        continue

                if current_price >= order.take_profit:
                    order.price_moved_past_tp = True
                    actions.append({
                        "action": "cancel",
                        "order_id": order_id,
                        "reason": "price_reached_tp_without_fill"
                    })
                    orders_to_remove.append(order_id)
                    continue

            # ── Timeout check ────────────────────────────────

            if elapsed >= order.max_wait_seconds:
                logger.info(
                    f"Order {order_id} timed out after "
                    f"{elapsed:.0f}s. Cancelling.")
                actions.append({
                    "action": "cancel",
                    "order_id": order_id,
                    "reason": "timeout"
                })
                orders_to_remove.append(order_id)
                continue

            # ── Stale order check ────────────────────────────

            # If price moved significantly away from entry (wrong direction)
            if order.direction == "short":
                distance_pct = (
                    (order.entry_price - current_price) / order.entry_price * 100)
                if distance_pct > 1.5:  # Price dropped 1.5% below entry
                    logger.info(
                        f"Price moved {distance_pct:.1f}% below short entry. "
                        f"Cancelling stale order.")
                    actions.append({
                        "action": "cancel",
                        "order_id": order_id,
                        "reason": "price_moved_away"
                    })
                    orders_to_remove.append(order_id)
                    continue

            elif order.direction == "long":
                distance_pct = (
                    (current_price - order.entry_price) / order.entry_price * 100)
                if distance_pct > 1.5:
                    actions.append({
                        "action": "cancel",
                        "order_id": order_id,
                        "reason": "price_moved_away"
                    })
                    orders_to_remove.append(order_id)
                    continue

        # Cleanup
        for oid in orders_to_remove:
            self.pending_orders.pop(oid, None)

        return actions

    def _handle_missed_fill(self, order: PendingOrder) -> Dict:
        """
        Handle a missed fill. Strategy depends on retry count
        and Claude's original confidence level.
        """
        order.retry_count += 1

        if order.retry_count > order.max_retries:
            logger.info(f"Max retries reached for {order.pair}. Giving up.")
            return {
                "action": "cancel",
                "order_id": order.order_id,
                "reason": "max_retries_exceeded"
            }

        # ── Retry Strategy ───────────────────────────────────

        # Attempt 1: Adjust limit price by 0.15% toward current price
        # Attempt 2: Adjust by another 0.15%
        # Attempt 3: Switch to market order if confidence >= 0.7

        if order.retry_count <= 2:
            # Adjust the limit price
            adjustment = order.entry_price * 0.0015 * order.retry_count

            if order.direction == "short":
                new_entry = order.entry_price - adjustment
            else:
                new_entry = order.entry_price + adjustment

            order.price_adjustment += adjustment
            order.entry_price = round(new_entry, 2)

            logger.info(
                f"Retry #{order.retry_count}: Adjusting {order.direction} "
                f"entry to ${new_entry:.2f} "
                f"(original: ${order.original_entry:.2f})")

            # Recalculate R:R with new entry
            risk = abs(new_entry - order.stop_loss)
            reward = abs(new_entry - order.take_profit)
            new_rr = reward / risk if risk > 0 else 0

            if new_rr < RULES.min_rr_ratio * 0.8:  # Allow 20% slack on retries
                logger.warning(
                    f"Adjusted R:R ({new_rr:.2f}) too low. Cancelling.")
                return {
                    "action": "cancel",
                    "order_id": order.order_id,
                    "reason": "rr_degraded_on_retry"
                }

            return {
                "action": "modify",
                "order_id": order.order_id,
                "new_entry": new_entry,
                "direction": order.direction,
                "pair": order.pair,
                "stop_loss": order.stop_loss,
                "take_profit": order.take_profit,
                "leverage": order.leverage,
                "size_usd": order.size_usd,
                "entry_type": "limit",
                "reason": f"retry_{order.retry_count}_adjusted_price"
            }

        elif order.retry_count == 3 and order.claude_confidence >= 0.7:
            # High confidence — switch to market order
            logger.info(
                f"Retry #3: Switching to MARKET order "
                f"(confidence: {order.claude_confidence})")

            return {
                "action": "market_entry",
                "order_id": order.order_id,
                "direction": order.direction,
                "pair": order.pair,
                "stop_loss": order.stop_loss,
                "take_profit": order.take_profit,
                "leverage": order.leverage,
                "size_usd": order.size_usd,
                "reason": "retry_3_market_fallback"
            }

        else:
            return {
                "action": "cancel",
                "order_id": order.order_id,
                "reason": "low_confidence_no_market_entry"
            }

    def _check_if_filled(self, order_id: str) -> bool:
        """Check if an order has been filled on Kraken"""
        open_orders = self.executor.get_open_orders()
        for order in open_orders:
            if order.get("id") == order_id:
                return False  # Still open
        # If not in open orders, it was either filled or cancelled
        return True

    def execute_action(self, action: Dict) -> bool:
        """Execute an action returned by check_pending_orders"""
        action_type = action.get("action")

        if action_type == "cancel":
            order_id = action.get("order_id")
            if order_id:
                self.executor.cancel_order(order_id)
                self.pending_orders.pop(order_id, None)
                logger.info(
                    f"Cancelled order {order_id}: {action.get('reason')}")
            return True

        elif action_type == "modify":
            # Cancel old order and place new one with adjusted price
            old_id = action.get("order_id")
            if old_id:
                self.executor.cancel_order(old_id)
                self.pending_orders.pop(old_id, None)

            # Place new limit order
            new_entry = action["new_entry"]
            if action["direction"] == "short":
                new_id = self.executor.place_short(
                    pair=action["pair"],
                    entry_price=new_entry,
                    stop_loss=action["stop_loss"],
                    take_profit=action["take_profit"],
                    leverage=action["leverage"],
                    balance_usd=action["size_usd"],
                    entry_type="limit"
                )
            else:
                new_id = self.executor.place_long(
                    pair=action["pair"],
                    entry_price=new_entry,
                    stop_loss=action["stop_loss"],
                    take_profit=action["take_profit"],
                    balance_usd=action["size_usd"],
                    entry_type="limit"
                )

            if new_id:
                # Track the new order with existing retry state
                old_order = None
                for oid, o in list(self.pending_orders.items()):
                    if o.pair == action["pair"]:
                        old_order = o
                        break

                self.track_order(
                    order_id=new_id,
                    pair=action["pair"],
                    direction=action["direction"],
                    entry_price=new_entry,
                    stop_loss=action["stop_loss"],
                    take_profit=action["take_profit"],
                    leverage=action["leverage"],
                    size_usd=action["size_usd"],
                    entry_type="limit",
                    claude_confidence=old_order.claude_confidence if old_order else 0,
                    exit_before=old_order.exit_before if old_order else "",
                )

                # Preserve retry count
                if new_id in self.pending_orders and old_order:
                    self.pending_orders[new_id].retry_count = old_order.retry_count
                    self.pending_orders[new_id].original_entry = old_order.original_entry

                logger.info(
                    f"Modified order: new entry ${new_entry:.2f}, "
                    f"retry #{old_order.retry_count if old_order else 0}")

            return new_id is not None

        elif action_type == "market_entry":
            # Cancel limit order and enter at market
            old_id = action.get("order_id")
            if old_id:
                self.executor.cancel_order(old_id)
                self.pending_orders.pop(old_id, None)

            if action["direction"] == "short":
                new_id = self.executor.place_short(
                    pair=action["pair"],
                    entry_price=0,  # Market order
                    stop_loss=action["stop_loss"],
                    take_profit=action["take_profit"],
                    leverage=action["leverage"],
                    balance_usd=action["size_usd"],
                    entry_type="market"
                )
            else:
                new_id = self.executor.place_long(
                    pair=action["pair"],
                    entry_price=0,
                    stop_loss=action["stop_loss"],
                    take_profit=action["take_profit"],
                    balance_usd=action["size_usd"],
                    entry_type="market"
                )

            if new_id:
                logger.info(f"Market order placed: {new_id}")
            return new_id is not None

        return False

    def get_status(self) -> Dict:
        """Get status of all pending orders for API/app"""
        return {
            "pending_count": len(self.pending_orders),
            "orders": [
                {
                    "order_id": o.order_id,
                    "pair": o.pair,
                    "direction": o.direction,
                    "entry_price": o.entry_price,
                    "original_entry": o.original_entry,
                    "retry_count": o.retry_count,
                    "elapsed_seconds": int(time.time() - o.created_at),
                    "price_high": o.price_high_since_placed,
                    "price_low": o.price_low_since_placed,
                }
                for o in self.pending_orders.values()
            ]
        }
