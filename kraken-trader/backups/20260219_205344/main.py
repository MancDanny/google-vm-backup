"""
KrakenAI Trader — Main Orchestrator
Ties together all components: price monitoring, indicators,
Tier 1 triggers, Claude analysis, and order execution.
Runs as a continuous loop on the VM.
"""

import time
import json
import os
import logging
import signal
import sys
from datetime import datetime, timezone
from typing import Dict, Optional

from config import (
    TRADING_PAIRS, TIMEFRAMES, TRIGGERS, RULES,
    REST_PAIR_MAP, API_HOST, API_PORT
)
from telegram_bot import TelegramPoller, send_trade_notification, send_error_notification, send_pnl_notification
from admin_agent import run_agent
from error_hook import init_error_hook, trigger_agent_on_error
from database import Database
from indicators import calculate_all_indicators
from tier1_logic import Tier1Logic
from claude_brain import ClaudeBrain
from kraken_executor import KrakenExecutor

# ── Logging Setup ────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("trader.log", mode="a"),
    ]
)
logger = logging.getLogger("main")

# Kraken interval mapping (minutes)
KRAKEN_INTERVALS = {
    "15m": 15,
    "1h": 60,
    "4h": 240,
    "1d": 1440,
    "1w": 10080,
}


class TradingBot:
    def __init__(self):
        self.db = Database()
        self.tier1 = Tier1Logic(self.db)
        self.brain = ClaudeBrain(self.db)
        self.executor = KrakenExecutor(self.db)
        self.running = True
        self.last_candle_fetch = {}  # (pair, tf) -> timestamp
        self.cycle_count = 0

        # Graceful shutdown
        signal.signal(signal.SIGINT, self._shutdown)
        signal.signal(signal.SIGTERM, self._shutdown)

    def _shutdown(self, signum, frame):
        logger.info("Shutdown signal received. Stopping gracefully...")
        self.running = False

    # ── Data Collection ──────────────────────────────────────

    def fetch_candles(self, pair: str, timeframe: str, force: bool = False):
        """Fetch OHLCV candles from Kraken and store in DB"""
        key = (pair, timeframe)
        interval = KRAKEN_INTERVALS.get(timeframe, 15)
        tf_seconds = TIMEFRAMES[timeframe]["seconds"]

        # Only fetch if enough time has passed
        last_fetch = self.last_candle_fetch.get(key, 0)
        elapsed = time.time() - last_fetch

        # Fetch at most once per candle period (or every 60s for 15m)
        min_interval = min(tf_seconds, 60) if not force else 0
        if elapsed < min_interval and not force:
            return

        try:
            candles = self.executor.get_ohlc(pair, interval=interval)
            if candles:
                self.db.upsert_candles_batch(pair, timeframe, candles)

                # Calculate and store indicators
                stored_candles = self.db.get_candles(pair, timeframe, limit=60)
                if len(stored_candles) >= 20:
                    indicators = calculate_all_indicators(stored_candles)
                    if indicators and stored_candles:
                        latest_ts = stored_candles[-1]["timestamp"]
                        self.db.upsert_indicators(
                            pair=pair, timeframe=timeframe,
                            timestamp=latest_ts,
                            rsi=indicators.get("rsi"),
                            bb_upper=indicators.get("bb_upper"),
                            bb_middle=indicators.get("bb_middle"),
                            bb_lower=indicators.get("bb_lower"),
                            ema_fast=indicators.get("ema_fast"),
                            ema_slow=indicators.get("ema_slow"),
                            volume_ma=indicators.get("volume_ma"),
                        )

                self.last_candle_fetch[key] = time.time()

        except Exception as e:
            logger.error(f"Error fetching candles {pair} {timeframe}: {e}")

    def fetch_orderbook(self, pair: str):
        """Fetch and store order book data"""
        try:
            ob = self.executor.get_orderbook(pair, count=25)
            if ob:
                self.db.log_orderbook(
                    pair=pair,
                    bid_wall_price=ob["largest_bid_wall"]["price"],
                    bid_wall_size=ob["largest_bid_wall"]["volume"],
                    ask_wall_price=ob["largest_ask_wall"]["price"],
                    ask_wall_size=ob["largest_ask_wall"]["volume"],
                    imbalance_ratio=ob["imbalance_ratio"],
                )
        except Exception as e:
            logger.error(f"Error fetching orderbook {pair}: {e}")

    def fetch_all_data(self):
        """Fetch candles for all pairs and timeframes"""
        for pair in TRADING_PAIRS:
            for tf in TIMEFRAMES:
                self.fetch_candles(pair, tf)
                time.sleep(0.5)  # Rate limit protection

            # Fetch orderbook less frequently
            if self.cycle_count % 4 == 0:  # Every ~60 seconds
                self.fetch_orderbook(pair)
                time.sleep(0.3)

    # ── Position Management ──────────────────────────────────

    def check_position_health(self):
        """Check open position for time-based exit or emergency conditions"""
        # Sync position with Kraken before health checks
        self.executor.sync_position_with_kraken()
        
        position = self.db.get_open_position()
        if not position:
            return

        pair = position["pair"]
        direction = position["direction"]
        pos_status = position.get("status", "open")

        # Cancel stale pending orders
        if pos_status == "pending":
            from datetime import datetime, timezone
            opened_at = datetime.fromisoformat(position["opened_at"])
            now = datetime.now(timezone.utc)
            minutes_waiting = (now - opened_at).total_seconds() / 60

            if minutes_waiting >= RULES.stale_order_timeout_minutes:
                kraken_order_id = position.get("kraken_order_id", "")
                if kraken_order_id:
                    # Check if order actually filled before cancelling!
                    if self.executor.is_order_filled(kraken_order_id):
                        logger.info(f"Stale check: {kraken_order_id} ({pair}) actually FILLED. Marking as open.")
                        self.db.update_position_status(position["id"], "open")
                        try:
                            from telegram_bot import send_message
                            send_message(f"🟢 *Order Filled*\n{pair} limit order filled after {minutes_waiting:.0f}min. Position now active.")
                        except Exception:
                            pass
                    else:
                        logger.warning(f"Stale order {kraken_order_id} ({pair}) — {minutes_waiting:.0f}min unfilled. Cancelling.")
                        self.executor.cancel_order(kraken_order_id)
                        self.db.close_position(position["id"], 0, 0, "stale_order_cancelled")
                    try:
                        from telegram_bot import send_message
                        send_message(f"⏰ *Stale Order Cancelled*\n{pair} limit order cancelled after {minutes_waiting:.0f} minutes unfilled.")
                    except Exception:
                        pass
                return

        # Get current price
        ticker = self.executor.get_ticker(pair)
        if not ticker:
            return

        current_price = ticker["last"]
        entry = position["entry_price"]
        leverage = position["leverage"]
        size = position["size_usd"]

        # Calculate P&L
        if direction == "short":
            pnl = (entry - current_price) / entry * size * leverage
        else:
            pnl = (current_price - entry) / entry * size * leverage

        # ── Trailing stop — lock in profits ──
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
                        msg = f"🔒 *Profit Locked*\n{pair} SL → ${new_stop:.2f}\nLocking ${RULES.trailing_lock2_amount:.0f} profit (current PnL: ${pnl:.2f})"
                    elif pnl >= RULES.trailing_lock1_trigger:
                        msg = f"🔒 *Profit Locked*\n{pair} SL → ${new_stop:.2f}\nLocking ${RULES.trailing_lock1_amount:.2f} profit (current PnL: ${pnl:.2f})"
                    else:
                        msg = f"🔓 *Breakeven Stop*\n{pair} SL moved to ${new_stop:.2f}\nTrade is now risk-free (PnL: ${pnl:.2f})"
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
                send_message(f"🟢 *Trailing Stop Hit*\n{pair} closed at ${current_price:.2f}\nPnL: ${pnl:.2f}")
            except Exception:
                pass
            return

        elif direction == "short" and new_stop > 0 and current_price >= new_stop and pnl > 0:
            logger.warning(f"TRAILING STOP HIT: {pair} price ${current_price} >= SL ${new_stop}. Closing for profit.")
            self.executor.close_position(pair, reason="trailing_stop")
            try:
                from telegram_bot import send_message
                send_message(f"🟢 *Trailing Stop Hit*\n{pair} closed at ${current_price:.2f}\nPnL: ${pnl:.2f}")
            except Exception:
                pass
            return

        # ── Auto-close conditions ────────────────────────────

        # 1. Max duration exceeded
        opened_at = datetime.fromisoformat(position["opened_at"])
        now = datetime.now(timezone.utc)
        hours_held = (now - opened_at).total_seconds() / 3600

        if hours_held >= RULES.max_position_duration_hours:
            logger.warning(f"Max duration reached ({hours_held:.1f}h). Closing position.")
            self.executor.close_position(pair, reason="max_duration")
            return

        # 2. Exit before time
        if position.get("exit_before"):
            exit_time = datetime.fromisoformat(position["exit_before"])
            if now >= exit_time:
                logger.warning("Exit-before time reached. Closing position.")
                self.executor.close_position(pair, reason="exit_before_time")
                return

        # 3. Max loss exceeded (backup to Kraken's stop loss)
        if pnl <= -RULES.max_loss_per_trade:
            logger.warning(f"Max loss exceeded (${pnl:.2f}). Emergency close.")
            self.executor.close_position(pair, reason="max_loss_exceeded")
            return

        # 4. Daily loss limit
        daily = self.db.get_daily_pnl()
        if daily["total_pnl"] + pnl <= -RULES.max_daily_loss:
            logger.warning("Daily loss limit would be exceeded. Closing position.")
            self.executor.close_position(pair, reason="daily_loss_limit")
            return

    # ── Main Loop ────────────────────────────────────────────

    def run(self):
        """Main trading loop"""
        logger.info("=" * 60)
        logger.info("KrakenAI Trader starting up")
        logger.info(f"Monitoring pairs: {TRADING_PAIRS}")
        logger.info(f"Auto-execute: ENABLED")
        logger.info("=" * 60)

        # Initial data fetch
        logger.info("Fetching initial market data...")
        for pair in TRADING_PAIRS:
            for tf in TIMEFRAMES:
                self.fetch_candles(pair, tf, force=True)
                time.sleep(1)  # Be gentle on rate limits during startup
        logger.info("Initial data fetch complete.")
        # Start Telegram bot
        telegram_poller = TelegramPoller(agent_runner=run_agent)
        telegram_poller.start()
        init_error_hook(run_agent, lambda msg: telegram_poller and __import__('telegram_bot').send_message(msg))


        # Check balance
        balance = self.executor.get_usd_balance()
        logger.info(f"Available balance: ${balance}")

        while self.running:
            try:
                self.cycle_count += 1
                cycle_start = time.time()

                # 1. Fetch latest data
                self.fetch_all_data()

                # 2. Check position health
                self.check_position_health()

                # 3. Run Tier 1 scan across all pairs
                triggered_pairs = self.tier1.scan_all_pairs()

                # 4. For triggered pairs, call Claude (Tier 2)
                for pair, reasons in triggered_pairs:
                    logger.info(f"Tier 1 triggered for {pair}: {reasons}")

                    # Get market summary
                    summary = self.tier1.get_market_summary(pair)
                    if not summary:
                        continue

                    # Get current balance
                    balance = self.executor.get_usd_balance()
                    if balance < 5:  # Minimum balance to trade
                        logger.warning(f"Balance too low: ${balance}")
                        continue

                    # Call Claude
                    decision = self.brain.analyze(summary, reasons, balance)

                    if decision:
                        action = decision.get("action", "no_trade")
                        confidence = decision.get("confidence", 0)
                        reasoning = decision.get("reasoning", "")

                        logger.info(
                            f"Claude decision: {action} "
                            f"(confidence: {confidence}) — {reasoning}")

                        # Execute if it's a trade action
                        if action not in ["no_trade", "hold"]:
                            success = self.executor.execute_decision(
                                decision, balance)
                            if success:
                                logger.info(f"Trade executed successfully!")
                                try:
                                    from telegram_bot import send_message
                                    entry = decision.get("entry_price", 0)
                                    sl = decision.get("stop_loss", 0)
                                    tp = decision.get("take_profit", 0)
                                    lev = decision.get("leverage", 1)
                                    etype = decision.get("entry_type", "limit")
                                    icon = "🔴" if action == "place_short" else "🟢" if action == "place_long" else "📊"
                                    direction = "SHORT" if "short" in action else "LONG" if "long" in action else action.upper()
                                    send_message(
                                        f"{icon} *Trade Executed*\n"
                                        f"*{pair}* {direction} {lev}x\n"
                                        f"Entry: ${entry} ({etype})\n"
                                        f"SL: ${sl} | TP: ${tp}\n"
                                        f"Confidence: {confidence}\n"
                                        f"_{reasoning[:150]}_"
                                    )
                                except Exception as e:
                                    logger.error(f"Telegram notification failed: {e}")
                            else:
                                logger.error("Trade execution failed!")
                                try:
                                    from telegram_bot import send_message
                                    send_message(f"❌ *Trade Failed*\n{pair} {action}\n_{reasoning[:150]}_")
                                except Exception:
                                    pass

                    # Record that we called Claude for cooldown
                    self.tier1.record_tier2_call(pair)

                    # Don't spam Claude calls
                    time.sleep(2)

                # 5. Periodic cleanup (every 100 cycles)
                if self.cycle_count % 100 == 0:
                    self.db.cleanup_old_candles(max_age_days=30)

                # 6. Wait for next cycle
                cycle_time = time.time() - cycle_start
                sleep_time = max(0, TRIGGERS.price_poll_seconds - cycle_time)

                if self.cycle_count % 20 == 0:  # Log every ~5 minutes
                    pos = self.db.get_open_position()
                    pos_str = f"Position: {pos['pair']} {pos['direction']}" if pos else "No position"
                    logger.info(
                        f"Cycle {self.cycle_count} | "
                        f"Balance: ${balance:.2f} | "
                        f"{pos_str} | "
                        f"Cycle time: {cycle_time:.1f}s")

                time.sleep(sleep_time)

            except KeyboardInterrupt:
                break
            except Exception as e:
                logger.error(f"Main loop error: {e}", exc_info=True)
                time.sleep(30)  # Wait before retrying

        logger.info("Trading bot stopped.")


# ── API Server (runs in background thread) ───────────────

def start_api_server(db: Database, executor: KrakenExecutor, brain: ClaudeBrain = None):
    """Start the REST API server for the Android app"""
    try:
        from flask import Flask, jsonify, request
    except ImportError:
        logger.warning("Flask not installed. API server will not start.")
        return

    app = Flask(__name__)

    @app.route("/api/status")
    def status():
        balance = executor.get_usd_balance()
        position = db.get_open_position()
        daily = db.get_daily_pnl()
        cost = brain.get_cost_summary() if brain else {}
        return jsonify({
            "status": "running",
            "balance": balance,
            "position": position,
            "daily_pnl": daily,
            "api_cost": cost,
        })

    @app.route("/api/trades")
    def trades():
        limit = request.args.get("limit", 20, type=int)
        return jsonify(db.get_trade_history(limit=limit))

    @app.route("/api/stats")
    def stats():
        return jsonify(db.get_trade_stats())

    @app.route("/api/claude-logs")
    def claude_logs():
        limit = request.args.get("limit", 10, type=int)
        return jsonify(db.get_claude_logs(limit=limit))

    @app.route("/api/cost")
    def api_cost():
        """Detailed API cost breakdown"""
        if brain:
            return jsonify(brain.get_cost_summary())
        return jsonify({"error": "Claude brain not initialized"})

    @app.route("/api/model", methods=["GET"])
    def get_model():
        """Get current Claude model"""
        from config import CLAUDE_TIER, CLAUDE_MODEL, CLAUDE_MODELS
        return jsonify({
            "tier": CLAUDE_TIER,
            "model": CLAUDE_MODEL,
            "available": list(CLAUDE_MODELS.keys()),
            "costs": {
                k: {"input": v["input_cost_per_mtok"], "output": v["output_cost_per_mtok"]}
                for k, v in CLAUDE_MODELS.items()
            }
        })

    @app.route("/api/model", methods=["POST"])
    def set_model():
        """Switch Claude model tier (requires restart to take effect)"""
        data = request.json or {}
        new_tier = data.get("tier", "")
        if new_tier in ["haiku", "sonnet", "opus"]:
            # Write to env file for persistence across restarts
            import subprocess
            subprocess.run(
                ["sed", "-i",
                 f's/CLAUDE_TIER=.*/CLAUDE_TIER="{new_tier}"/',
                 os.path.expanduser("~/.env")],
                check=False
            )
            return jsonify({
                "success": True,
                "message": f"Model set to {new_tier}. Restart bot to apply.",
                "tier": new_tier
            })
        return jsonify({"success": False, "message": "Invalid tier"}), 400

    @app.route("/api/prices/<pair>")
    def prices(pair):
        pair = pair.replace("-", "/")
        tf = request.args.get("tf", "15m")
        limit = request.args.get("limit", 50, type=int)
        candles = db.get_candles(pair, tf, limit=limit)
        indicators = db.get_latest_indicators(pair, tf)
        return jsonify({"candles": candles, "indicators": indicators})

    @app.route("/api/close", methods=["POST"])
    def close_position():
        data = request.json or {}
        pair = data.get("pair", "SOL/USD")
        success = executor.close_position(pair, reason="manual_app")
        return jsonify({"success": success})

    @app.route("/api/cancel-orders", methods=["POST"])
    def cancel_orders():
        count = executor.cancel_all_orders()
        return jsonify({"cancelled": count})

    import threading
    server_thread = threading.Thread(
        target=lambda: app.run(host=API_HOST, port=API_PORT, debug=False),
        daemon=True
    )
    server_thread.start()
    logger.info(f"API server started on {API_HOST}:{API_PORT}")


# ── Entry Point ──────────────────────────────────────────

if __name__ == "__main__":
    bot = TradingBot()

    # Start API server in background
    start_api_server(bot.db, bot.executor, bot.brain)

    # Run the main trading loop
    bot.run()
