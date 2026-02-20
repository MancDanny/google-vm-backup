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

try:
    from config import PAPER_TRADING
except ImportError:
    PAPER_TRADING = False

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

    def _get_paper_balance(self):
        import sqlite3
        try:
            conn = sqlite3.connect('trading_data.db')
            r = conn.execute("SELECT value FROM paper_balance WHERE id=1").fetchone()
            conn.close()
            return float(r[0]) if r else 100.0
        except:
            return 100.0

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
        if PAPER_TRADING:
            import uuid
            fid = "PAPER-" + uuid.uuid4().hex[:12].upper()
            logger.info(f"[PAPER] {direction} {order_type} {volume:.6f} {pair} @ ${price} lev={leverage} -> {fid}")
            return fid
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

    def _place_sl_and_tp(self, pair: str, direction: str, volume: float,
                         stop_loss: float, take_profit: float,
                         leverage: int = 1):
        """
        Place SL and TP as two separate orders after entry fills.
        For shorts: SL = buy stop-loss, TP = buy limit
        For longs: SL = sell stop-loss, TP = sell limit
        """
        if direction == "short":
            close_direction = "buy"
        else:
            close_direction = "sell"

        if stop_loss > 0:
            sl_id = self.place_order(
                pair=pair,
                direction=close_direction,
                order_type="stop-loss",
                volume=volume,
                price=stop_loss,
                leverage=leverage if leverage > 1 else None,
            )
            if sl_id:
                logger.info(f"SL {close_direction} placed: {sl_id} at ${stop_loss}")
            else:
                logger.error(f"FAILED to place SL at ${stop_loss}!")

        if take_profit > 0:
            tp_id = self.place_order(
                pair=pair,
                direction=close_direction,
                order_type="limit",
                volume=volume,
                price=take_profit,
                leverage=leverage if leverage > 1 else None,
            )
            if tp_id:
                logger.info(f"TP {close_direction} placed: {tp_id} at ${take_profit}")
            else:
                logger.error(f"FAILED to place TP at ${take_profit}!")

    def _cancel_pair_orders(self, pair: str):
        """Cancel all open orders for a specific pair (cleanup after SL/TP triggers)."""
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

    def place_short(self, pair: str, entry_price: float, stop_loss: float,
                    take_profit: float, leverage: int = 10,
                    balance_usd: float = None,
                    entry_type: str = "limit") -> Optional[str]:
        """
        Place a short entry order. SL and TP are placed separately after fill.
        """
        if balance_usd is None:
            balance_usd = self.get_usd_balance()

        notional = (balance_usd * 0.90) * leverage
        volume = notional / entry_price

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
                self._place_sl_and_tp(pair, "short", volume, stop_loss, take_profit, leverage)
                logger.info(f"Short market entry filled — SL ${stop_loss} and TP ${take_profit} placed")
            else:
                logger.info(f"Short limit {order_id} placed at ${entry_price}. SL/TP will be set after fill.")

        return order_id


    def place_long(self, pair: str, entry_price: float, stop_loss: float,
                   take_profit: float, balance_usd: float = None,
                   entry_type: str = "limit") -> Optional[str]:
        """
        Place a long entry order. SL and TP are placed separately after fill.
        """
        if balance_usd is None:
            balance_usd = self.get_usd_balance()

        volume = (balance_usd * 0.90) / entry_price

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
                    leverage = db_pos.get("leverage", 10)  # Use DB leverage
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

            notional = size * lev

            fees = round(notional * 0.0052, 2)

            pnl = round(pnl - fees, 2)

            self.db.log_trade(
                pair=pair, direction=direction,
                entry_price=entry, close_price=close_price,
                leverage=lev, size_usd=size,
                pnl=pnl, fees=fees,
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
            if PAPER_TRADING and str(kraken_order_id).startswith("PAPER-"):
                self.db.update_position_status(pos_id, "open")
                tp = db_pos.get("take_profit", 0)
                sl = db_pos.get("stop_loss", 0)
                entry_price = db_pos.get("entry_price", 0)
                size = db_pos.get("size_usd", 0)
                lev = db_pos.get("leverage", 1)
                vol = (size * lev) / entry_price if direction == "short" and entry_price else size / entry_price if entry_price else 0
                logger.info(f"[PAPER] {pair} filled. SL ${sl} TP ${tp} simulated")
                return {"action": "filled", "details": f"[PAPER] {pair} filled"}

            kraken_status = self.get_order_status(kraken_order_id)

            if kraken_status == "closed":
                self.db.update_position_status(pos_id, "open")
                logger.info(f"SYNC: {pair} order filled — position now OPEN")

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
            if PAPER_TRADING:
                ticker = self.get_ticker(pair)
                if ticker:
                    px = ticker["last"]
                    entry = db_pos["entry_price"]
                    sl = db_pos.get("stop_loss", 0)
                    tp = db_pos.get("take_profit", 0)
                    lev = db_pos.get("leverage", 1)
                    size = db_pos.get("size_usd", 0)
                    hit_sl = (sl and px >= sl) if direction == "short" else (sl and px <= sl)
                    hit_tp = (tp and px <= tp) if direction == "short" else (tp and px >= tp)
                    if hit_sl or hit_tp:
                        reason = "take_profit_hit" if hit_tp else "stop_loss_triggered"
                        cp = tp if hit_tp else sl
                        pnl = ((entry - cp) / entry * size * lev) if direction == "short" else ((cp - entry) / entry * size * lev) if entry else 0
                        notional = size * lev
                        fees = round(notional * 0.0052, 2)
                        pnl = round(pnl - fees, 2)
                        self.db.close_position(pos_id, cp, pnl, reason)
                        from datetime import datetime as dtc, timezone
                        oa = db_pos["opened_at"]
                        ca = dtc.now(timezone.utc).isoformat()
                        dur = (dtc.fromisoformat(ca) - dtc.fromisoformat(oa)).total_seconds() / 60
                        self.db.log_trade(pair=pair, direction=direction, entry_price=entry,
                            close_price=cp, leverage=lev, size_usd=size, pnl=pnl, fees=fees,
                            opened_at=oa, closed_at=ca, duration_minutes=round(dur, 1), close_reason=reason)
                        self.db.update_daily_pnl(pnl, pnl > 0)
                        logger.warning(f"[PAPER] {pair} {direction} {reason}! ${cp:.2f} PnL: ${pnl:.2f}")
                        return {"action": reason, "details": f"[PAPER] PnL: ${pnl:.2f}"}
                    return {"action": "none", "details": f"[PAPER] {pair} open (${px:.2f} SL:{sl} TP:{tp})"}

            position_gone = False

            if direction == "short":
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
                base_asset = pair.split("/")[0]
                balance = self.get_balance()
                coin_balance = 0
                for key in [base_asset, f"X{base_asset}", f"XX{base_asset}"]:
                    if key in balance:
                        coin_balance = float(balance[key])
                        break
                position_gone = coin_balance < 0.0001

            if position_gone:
                self._cancel_pair_orders(pair)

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

                from datetime import datetime as dt_cls
                from datetime import timezone
                opened_at = db_pos["opened_at"]
                closed_at = dt_cls.now(timezone.utc).isoformat()
                opened_dt = dt_cls.fromisoformat(opened_at)
                closed_dt = dt_cls.fromisoformat(closed_at)
                duration = (closed_dt - opened_dt).total_seconds() / 60

                notional = size * lev

                fees = round(notional * 0.0052, 2)

                pnl = round(pnl - fees, 2)

                self.db.log_trade(
                    pair=pair, direction=direction,
                    entry_price=entry, close_price=close_price,
                    leverage=lev, size_usd=size,
                    pnl=pnl, fees=fees,
                    opened_at=opened_at, closed_at=closed_at,
                    duration_minutes=round(duration, 1),
                    close_reason=reason,
                )
                self.db.update_daily_pnl(round(pnl, 2), pnl > 0)

                logger.warning(f"SYNC: {pair} {direction} {reason}! PnL: ${pnl:.2f}")
                return {"action": reason, "details": f"{pair} {direction} {reason}. PnL: ${pnl:.2f}"}

            return {"action": "none", "details": f"{pair} {direction} still active"}

        return {"action": "none", "details": "No sync needed"}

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

        if action == "place_long":
            confidence = decision.get("confidence", 0)
            if confidence < 0.85:
                logger.info(f"Long blocked: confidence {confidence} < 0.85 threshold. Shorts preferred.")
                return True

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
