"""
KrakenAI Trader — Kraken Executor
Handles all Kraken API interactions: balance, orders, positions
"""

import time
import hmac
import hashlib
import base64
import urllib.parse
import logging
import requests
from typing import Dict, Optional, List, Tuple
from datetime import datetime, timezone

from config import KRAKEN_API_KEY, KRAKEN_API_SECRET, REST_PAIR_MAP, RULES
from database import Database

logger = logging.getLogger(__name__)

KRAKEN_API_URL = "https://api.kraken.com"


class KrakenExecutor:
    def __init__(self, db: Database):
        self.db = db
        self.api_key = KRAKEN_API_KEY
        self.api_secret = KRAKEN_API_SECRET

    # ── Authentication ───────────────────────────────────────

    def _sign(self, urlpath: str, data: dict) -> dict:
        """Generate Kraken API signature"""
        postdata = urllib.parse.urlencode(data)
        encoded = (str(data["nonce"]) + postdata).encode()
        message = urlpath.encode() + hashlib.sha256(encoded).digest()
        mac = hmac.new(
            base64.b64decode(self.api_secret),
            message,
            hashlib.sha512
        )
        sigdigest = base64.b64encode(mac.digest())
        return {
            "API-Key": self.api_key,
            "API-Sign": sigdigest.decode()
        }

    def _private_request(self, endpoint: str, data: dict = None) -> Dict:
        """Make authenticated request to Kraken"""
        if data is None:
            data = {}
        urlpath = f"/0/private/{endpoint}"
        data["nonce"] = str(int(time.time() * 1000))
        headers = self._sign(urlpath, data)

        try:
            resp = requests.post(
                f"{KRAKEN_API_URL}{urlpath}",
                headers=headers,
                data=data,
                timeout=30
            )
            result = resp.json()
            if result.get("error"):
                logger.error(f"Kraken API error: {result['error']}")
            return result
        except Exception as e:
            logger.error(f"Kraken request failed: {e}")
            return {"error": [str(e)]}

    def _public_request(self, endpoint: str, params: dict = None) -> Dict:
        """Make public request to Kraken"""
        try:
            resp = requests.get(
                f"{KRAKEN_API_URL}/0/public/{endpoint}",
                params=params,
                timeout=30
            )
            return resp.json()
        except Exception as e:
            logger.error(f"Kraken public request failed: {e}")
            return {"error": [str(e)]}

    # ── Account Info ─────────────────────────────────────────

    def get_balance(self) -> Dict:
        """Get account balance"""
        result = self._private_request("Balance")
        if result.get("error"):
            return {}
        return result.get("result", {})

    def get_usd_balance(self) -> float:
        """Get available USD balance"""
        balance = self.get_balance()
        # Kraken uses ZUSD for USD
        usd = float(balance.get("ZUSD", 0))
        return round(usd, 2)

    def get_trade_balance(self) -> Dict:
        """Get trade balance (includes margin info)"""
        result = self._private_request("TradeBalance", {"asset": "ZUSD"})
        if result.get("error"):
            return {}
        return result.get("result", {})

    def get_open_orders(self) -> List[Dict]:
        """Get all open orders"""
        result = self._private_request("OpenOrders")
        if result.get("error"):
            return []
        orders = result.get("result", {}).get("open", {})
        return [{"id": k, **v} for k, v in orders.items()]

    def get_open_positions(self) -> List[Dict]:
        """Get all open positions"""
        result = self._private_request("OpenPositions")
        if result.get("error"):
            return []
        positions = result.get("result", {})
        return [{"id": k, **v} for k, v in positions.items()]

    def get_order_status(self, order_id: str) -> str:
        """Check if an order is pending, filled (closed), or cancelled"""
        result = self._private_request("QueryOrders", {"txid": order_id})
        if result.get("error"):
            return "unknown"
        order_info = result.get("result", {}).get(order_id, {})
        return order_info.get("status", "unknown")

    def is_order_filled(self, order_id: str) -> bool:
        """Check if a specific order has been filled"""
        return self.get_order_status(order_id) == "closed"

    # ── Market Data ──────────────────────────────────────────

    def get_ticker(self, pair: str) -> Optional[Dict]:
        """Get current ticker for a pair"""
        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))
        result = self._public_request("Ticker", {"pair": kraken_pair})
        if result.get("error"):
            return None
        ticker_data = result.get("result", {})
        if ticker_data:
            key = list(ticker_data.keys())[0]
            data = ticker_data[key]
            return {
                "ask": float(data["a"][0]),
                "bid": float(data["b"][0]),
                "last": float(data["c"][0]),
                "volume_24h": float(data["v"][1]),
                "high_24h": float(data["h"][1]),
                "low_24h": float(data["l"][1]),
            }
        return None

    def get_ohlc(self, pair: str, interval: int = 15, since: int = None) -> List[tuple]:
        """
        Get OHLCV data.
        interval: 1, 5, 15, 30, 60, 240, 1440, 10080, 21600
        Returns list of (timestamp, open, high, low, close, volume)
        """
        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))
        params = {"pair": kraken_pair, "interval": interval}
        if since:
            params["since"] = since

        result = self._public_request("OHLC", params)
        if result.get("error"):
            return []

        ohlc_data = result.get("result", {})
        # Remove 'last' key
        ohlc_data.pop("last", None)

        candles = []
        if ohlc_data:
            key = list(ohlc_data.keys())[0]
            for row in ohlc_data[key]:
                candles.append((
                    int(row[0]),       # timestamp
                    float(row[1]),     # open
                    float(row[2]),     # high
                    float(row[3]),     # low
                    float(row[4]),     # close
                    float(row[6]),     # volume
                ))

        return candles

    def get_orderbook(self, pair: str, count: int = 25) -> Optional[Dict]:
        """Get order book depth"""
        kraken_pair = REST_PAIR_MAP.get(pair, pair.replace("/", ""))
        result = self._public_request("Depth", {
            "pair": kraken_pair, "count": count
        })
        if result.get("error"):
            return None

        depth = result.get("result", {})
        if depth:
            key = list(depth.keys())[0]
            data = depth[key]
            bids = [(float(p), float(v)) for p, v, _ in data.get("bids", [])]
            asks = [(float(p), float(v)) for p, v, _ in data.get("asks", [])]

            # Calculate walls and imbalance
            total_bid_vol = sum(v for _, v in bids)
            total_ask_vol = sum(v for _, v in asks)
            imbalance = total_bid_vol / total_ask_vol if total_ask_vol > 0 else 0

            # Find largest walls
            largest_bid = max(bids, key=lambda x: x[1]) if bids else (0, 0)
            largest_ask = max(asks, key=lambda x: x[1]) if asks else (0, 0)

            return {
                "bids": bids,
                "asks": asks,
                "total_bid_volume": round(total_bid_vol, 2),
                "total_ask_volume": round(total_ask_vol, 2),
                "imbalance_ratio": round(imbalance, 3),
                "largest_bid_wall": {"price": largest_bid[0], "volume": largest_bid[1]},
                "largest_ask_wall": {"price": largest_ask[0], "volume": largest_ask[1]},
            }
        return None

    # ── Order Placement ──────────────────────────────────────

    def place_order(self, pair: str, direction: str, order_type: str,
                    volume: float, price: float = None,
                    leverage: int = None,
                    stop_loss: float = None,
                    take_profit: float = None) -> Optional[str]:
        """
        Place an order on Kraken.
        direction: 'buy' or 'sell'
        order_type: 'market' or 'limit'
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

        if leverage and leverage > 1:
            data["leverage"] = str(leverage)

        # Add stop loss as close order
        if stop_loss:
            data["close[ordertype]"] = "stop-loss"
            data["close[price]"] = str(round(stop_loss, 2))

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

    def place_short(self, pair: str, entry_price: float, stop_loss: float,
                    take_profit: float, leverage: int = 10,
                    balance_usd: float = None,
                    entry_type: str = "limit") -> Optional[str]:
        """
        Convenience method to place a short position.
        Calculates volume from balance and leverage.
        """
        if balance_usd is None:
            balance_usd = self.get_usd_balance()

        # Calculate volume (number of coins to sell)
        notional = balance_usd * leverage
        volume = notional / entry_price

        order_id = self.place_order(
            pair=pair,
            direction="sell",
            order_type=entry_type,
            volume=volume,
            price=entry_price if entry_type == "limit" else None,
            leverage=leverage,
            stop_loss=stop_loss,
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

            # TP placed after entry fills (for limits) or immediately (for market)
            if entry_type == "market":
                self._place_take_profit(pair, "buy", volume, take_profit)
                logger.info(f"Short market fill — TP buy placed at ${take_profit}")
            else:
                logger.info(f"Short limit order {order_id} placed (PENDING). TP ${take_profit} will be set after fill.")

        return order_id

    def check_and_place_tp_short(self, pair: str, order_id: str, volume: float, take_profit: float) -> bool:
        """Check if a short sell order has filled and place the TP buy if so."""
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

    def place_long(self, pair: str, entry_price: float, stop_loss: float,
                   take_profit: float, balance_usd: float = None,
                   entry_type: str = "limit") -> Optional[str]:
        """
        Convenience method to place a long position (no leverage).
        """
        if balance_usd is None:
            balance_usd = self.get_usd_balance()

        volume = balance_usd / entry_price

        order_id = self.place_order(
            pair=pair,
            direction="buy",
            order_type=entry_type,
            volume=volume,
            price=entry_price if entry_type == "limit" else None,
            leverage=1,
            stop_loss=stop_loss,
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

            if entry_type == "limit":
                logger.info(f"Buy order {order_id} placed (PENDING). TP ${take_profit} will be set after fill.")
            else:
                logger.info(f"Market buy {order_id} filled. TP ${take_profit} queued.")

        return order_id

    def check_and_place_tp(self, pair: str, order_id: str, volume: float, take_profit: float) -> bool:
        """Check if a buy order has filled and place the TP sell if so. Only fires once."""
        # Check if TP already placed by looking for open sell orders at TP price
        open_orders = self._private_request("OpenOrders", {})
        if not open_orders.get("error"):
            for oid, o in open_orders.get("result", {}).get("open", {}).items():
                desc = o.get("descr", {})
                if desc.get("type") == "sell" and str(round(take_profit, 2)) in str(desc.get("price", "")):
                    return True  # TP already placed

        result = self._private_request("QueryOrders", {"txid": order_id, "trades": True})
        if result.get("error"):
            return False
        order_info = result.get("result", {}).get(order_id, {})
        status = order_info.get("status", "")
        if status == "closed":
            logger.info(f"Buy {order_id} filled. Placing TP sell at ${take_profit}")
            # Mark position as open (was pending while limit order waited)
            db_pos = self.db.get_open_position()
            if db_pos and db_pos.get("status") == "pending":
                self.db.update_position_status(db_pos["id"], "open")
                logger.info(f"Position {db_pos['id']} marked as OPEN (filled)")
            tp_id = self._place_take_profit(pair, "sell", volume, take_profit)
            return tp_id is not None
        return False

    def _place_take_profit(self, pair: str, direction: str,
                           volume: float, price: float) -> Optional[str]:
        """Place a take-profit limit order"""
        return self.place_order(
            pair=pair,
            direction=direction,
            order_type="limit",
            volume=volume,
            price=price,
        )

    def close_position(self, pair: str, reason: str = "manual") -> bool:
        """Close an open position at market price.
        Handles margin shorts (via OpenPositions) and spot longs (via balance).
        Also handles pending (unfilled) orders by cancelling them.
        """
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
        return False

    def sync_position_with_kraken(self) -> dict:
        """
        Sync database position with actual Kraken state.
        Returns dict with action taken: {action: str, details: str}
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

                return {"action": "filled", "details": f"{pair} limit order filled, position now open, TP placed at ${tp}"}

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

    def sync_position_with_kraken(self) -> dict:
        """
        Sync database position with actual Kraken state.
        Returns dict with action taken: {action: str, details: str}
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

    def sync_position_with_kraken(self) -> dict:
        """
        Sync database position with actual Kraken state.
        Returns dict with action taken: {action: str, details: str}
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

    def cancel_order(self, order_id: str) -> bool:
        """Cancel an open order"""
        result = self._private_request("CancelOrder", {"txid": order_id})
        if result.get("error"):
            logger.error(f"Cancel failed: {result['error']}")
            return False
        logger.info(f"Order cancelled: {order_id}")
        return True

    def cancel_all_orders(self) -> int:
        """Cancel all open orders"""
        result = self._private_request("CancelAll")
        if result.get("error"):
            return 0
        count = result.get("result", {}).get("count", 0)
        logger.info(f"Cancelled {count} orders")
        return count

    # ── Position Sync ────────────────────────────────────────

    def sync_position_with_kraken(self) -> None:
        """
        Synchronize database position status with Kraken reality.
        
        Every cycle checks:
        1. If pending order was filled -> mark as 'open'
        2. If pending order was cancelled -> close in DB
        3. If open long position has 0 balance -> SL triggered, close in DB
        """
        db_pos = self.db.get_open_position()
        if not db_pos:
            return
        
        pair = db_pos["pair"]
        direction = db_pos["direction"]
        pos_status = db_pos.get("status", "open")
        kraken_order_id = db_pos.get("kraken_order_id", "")
        
        logger.debug(f"Syncing position: {pair} {direction} status={pos_status}")
        
        # ── Check pending orders for fill/cancel ─────────────────
        if pos_status == "pending" and kraken_order_id:
            order_status = self.get_order_status(kraken_order_id)
            
            if order_status == "closed":
                # Order filled!
                logger.info(f"✓ Pending order {kraken_order_id} FILLED. Marking position as OPEN.")
                self.db.update_position_status(db_pos["id"], "open")
                
                # For longs, queue take profit order
                if direction == "long":
                    entry_price = db_pos["entry_price"]
                    take_profit = db_pos.get("take_profit", 0)
                    balance_usd = db_pos["size_usd"]
                    volume = balance_usd / entry_price
                    
                    if take_profit > 0:
                        logger.info(f"Setting TP sell at ${take_profit} for {volume:.8f} {pair.split('/')[0]}")
                        self._place_take_profit(pair, "sell", volume, take_profit)
                        
            elif order_status == "canceled":
                # Order cancelled (manually or by Kraken)
                logger.warning(f"✗ Order {kraken_order_id} was CANCELLED. Closing position in DB.")
                self.db.close_position(db_pos["id"], 0, 0, "order_cancelled")
                
            elif order_status == "unknown":
                # Query failed or order doesn't exist anymore
                logger.warning(f"? Order {kraken_order_id} status UNKNOWN. Checking open orders...")
                open_orders = self.get_open_orders()
                order_ids = [o.get("id") for o in open_orders]
                
                if kraken_order_id not in order_ids:
                    # Order gone from Kraken — assume cancelled
                    logger.warning(f"Order {kraken_order_id} not in open orders. Marking as cancelled.")
                    self.db.close_position(db_pos["id"], 0, 0, "order_gone")
        
        # ── Check open longs for stop-loss trigger ───────────────
        elif pos_status == "open" and direction == "long":
            # Check if we still have the coins
            base_asset = pair.split("/")[0]  # e.g. "SOL" from "SOL/USD"
            balance = self.get_balance()
            
            # Try various Kraken balance key formats
            coin_balance = 0
            for key in [base_asset, f"X{base_asset}", f"XX{base_asset}"]:
                if key in balance:
                    coin_balance = float(balance[key])
                    break
            
            # If we have no coins but DB says position is open -> SL triggered
            if coin_balance < 0.0001:  # Account for dust/rounding
                logger.warning(f"⚠ Long {pair} shows 0 balance but DB says OPEN. Stop-loss likely triggered!")
                
                # Get current price to calculate PnL
                ticker = self.get_ticker(pair)
                if ticker:
                    stop_loss = db_pos.get("stop_loss", 0)
                    close_price = stop_loss if stop_loss > 0 else ticker["last"]
                    
                    entry = db_pos["entry_price"]
                    size = db_pos["size_usd"]
                    lev = db_pos["leverage"]
                    
                    pnl = (close_price - entry) / entry * size * lev
                    
                    logger.info(f"Closing long in DB. Entry: ${entry}, Close: ${close_price}, PnL: ${pnl:.2f}")
                    self.db.close_position(db_pos["id"], close_price, round(pnl, 2), "stop_loss_detected")
                    
                    # Log the trade
                    opened_at = db_pos["opened_at"]
                    closed_at = datetime.now(timezone.utc).isoformat()
                    opened_dt = datetime.fromisoformat(opened_at)
                    closed_dt = datetime.fromisoformat(closed_at)
                    duration = (closed_dt - opened_dt).total_seconds() / 60
                    
                    self.db.log_trade(
                        pair=pair, direction="long",
                        entry_price=entry, close_price=close_price,
                        leverage=lev, size_usd=size,
                        pnl=round(pnl, 2), fees=0,
                        opened_at=opened_at, closed_at=closed_at,
                        duration_minutes=round(duration, 1),
                        close_reason="stop_loss_detected",
                    )
                    
                    self.db.update_daily_pnl(round(pnl, 2), pnl > 0)
                else:
                    logger.error("Could not get current price for PnL calculation")
                    self.db.close_position(db_pos["id"], 0, 0, "stop_loss_detected_no_price")

    
    # ── Execution from Claude Decision ───────────────────────

    def execute_decision(self, decision: Dict, balance_usd: float = None) -> bool:
        """
        Execute a validated Claude decision.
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
            # Cancel all open orders for the pair
            return self.cancel_all_orders() > 0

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
