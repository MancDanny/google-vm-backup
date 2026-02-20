"""
KrakenAI Trader — Tier 1 Logic
Local trigger conditions that determine when to call Claude (Tier 2)
Runs every 15 seconds, cheap/free, no API costs
"""

import time
import logging
from typing import Dict, List, Optional, Tuple
from datetime import datetime, timezone

from config import TRIGGERS, RULES, TIMEFRAMES, TRADING_PAIRS
from database import Database
from indicators import (
    calculate_all_indicators, price_relative_to_levels,
    analyze_trend, get_rsi_history
)

logger = logging.getLogger(__name__)


class Tier1Logic:
    def __init__(self, db: Database):
        self.db = db
        self.last_tier2_call = {}  # pair -> timestamp
        self.last_trigger_reasons = {}  # pair -> list of reasons

    def should_call_claude(self, pair: str) -> Tuple[bool, List[str]]:
        """
        Main entry point. Checks all conditions for a pair.
        Returns (should_call, list_of_trigger_reasons)
        """
        reasons = []

        # Check cooldown
        if not self._check_cooldown(pair):
            return False, ["cooldown_active"]

        # Check daily loss limit
        if self.db.check_daily_loss_limit(RULES.max_daily_loss):
            logger.warning(f"Daily loss limit reached. No more trades today.")
            return False, ["daily_loss_limit"]

        # Gather data for all timeframes
        tf_data = self._gather_timeframe_data(pair)
        if not tf_data:
            return False, ["insufficient_data"]

        # Check if position is open
        position = self.db.get_open_position()
        has_position = position is not None and position["pair"] == pair

        # ── TRIGGER CHECKS ───────────────────────────────────

        # 1. RSI extremes on any timeframe
        rsi_triggers = self._check_rsi_triggers(tf_data)
        reasons.extend(rsi_triggers)

        # 2. Price near key MA levels
        ma_triggers = self._check_ma_proximity(tf_data)
        reasons.extend(ma_triggers)

        # 3. Price near Bollinger Band levels
        bb_triggers = self._check_bb_proximity(tf_data)
        reasons.extend(bb_triggers)

        # 4. Multi-timeframe alignment
        alignment = self._check_timeframe_alignment(tf_data)
        reasons.extend(alignment)

        # 5. 4H candle close (always check on new candle)
        if self._is_4h_candle_close(pair):
            reasons.append("4h_candle_close")

        # 6. Position management triggers
        if has_position:
            pos_triggers = self._check_position_triggers(position, tf_data)
            reasons.extend(pos_triggers)

        # 7. Order book imbalance shift
        ob_triggers = self._check_orderbook_triggers(pair)
        reasons.extend(ob_triggers)

        # Determine if we should call Claude
        should_call = len(reasons) >= 3  # Need at least 2 trigger reasons
        # Exception: always call on 4H close or position danger
        if "4h_candle_close" in reasons or "position_near_stop" in reasons:
            should_call = len(reasons) >= 1

        if should_call:
            self.last_trigger_reasons[pair] = reasons
            logger.info(f"Tier 1 triggers for {pair}: {reasons}")

        return should_call, reasons

    def _check_cooldown(self, pair: str) -> bool:
        """Ensure minimum time between Claude calls"""
        last_call = self.last_tier2_call.get(pair, 0)
        elapsed = time.time() - last_call
        return elapsed >= TRIGGERS.tier2_cooldown_seconds

    def record_tier2_call(self, pair: str):
        """Record that a Tier 2 call was made"""
        self.last_tier2_call[pair] = time.time()

    def _gather_timeframe_data(self, pair: str) -> Dict:
        """Gather candles and indicators for all timeframes"""
        tf_data = {}
        for tf_name in ["15m", "1h", "4h", "1d"]:
            candles = self.db.get_candles(pair, tf_name, limit=60)
            if len(candles) < 20:
                continue
            indicators = calculate_all_indicators(candles)
            if not indicators:
                continue

            current_price = candles[-1]["close"]
            levels = price_relative_to_levels(current_price, indicators)
            trend = analyze_trend(candles)

            tf_data[tf_name] = {
                "candles": candles,
                "indicators": indicators,
                "levels": levels,
                "trend": trend["direction"],
                "trend_strength": trend["strength"],
                "price_change_pct": trend["price_change_pct"],
                "current_price": current_price,
            }

        return tf_data

    def _check_rsi_triggers(self, tf_data: Dict) -> List[str]:
        """Check RSI conditions across timeframes"""
        triggers = []

        for tf_name, data in tf_data.items():
            rsi = data["indicators"].get("rsi")
            if rsi is None:
                continue

            # Oversold on higher timeframes = potential bounce (avoid shorting)
            if rsi <= TRIGGERS.rsi_oversold:
                triggers.append(f"rsi_oversold_{tf_name}_{rsi:.1f}")

            # Overbought on higher timeframes = potential short entry
            elif rsi >= TRIGGERS.rsi_overbought:
                triggers.append(f"rsi_overbought_{tf_name}_{rsi:.1f}")

            # RSI crossing midline (momentum shift)
            if tf_name in ["1h", "4h"]:
                closes = [c["close"] for c in data["candles"]]
                rsi_hist = get_rsi_history(closes, lookback=3)
                if len(rsi_hist) >= 2:
                    prev_rsi = rsi_hist[-2]
                    curr_rsi = rsi_hist[-1]
                    # Crossing below 50 (bearish)
                    if prev_rsi > 50 and curr_rsi <= 50:
                        triggers.append(f"rsi_cross_below_50_{tf_name}")
                    # Crossing above 50 (bullish)
                    elif prev_rsi < 50 and curr_rsi >= 50:
                        triggers.append(f"rsi_cross_above_50_{tf_name}")

        return triggers

    def _check_ma_proximity(self, tf_data: Dict) -> List[str]:
        """Check if price is near key moving averages"""
        triggers = []

        for tf_name, data in tf_data.items():
            levels = data["levels"]

            # Near EMA fast (20)
            pct_from_ema_fast = abs(levels.get("pct_from_ema_fast", 999))
            if pct_from_ema_fast <= TRIGGERS.ma_proximity_pct:
                triggers.append(f"near_ema20_{tf_name}")

            # Near EMA slow (50)
            pct_from_ema_slow = abs(levels.get("pct_from_ema_slow", 999))
            if pct_from_ema_slow <= TRIGGERS.ma_proximity_pct:
                triggers.append(f"near_ema50_{tf_name}")

        return triggers

    def _check_bb_proximity(self, tf_data: Dict) -> List[str]:
        """Check if price is near Bollinger Band levels"""
        triggers = []

        for tf_name, data in tf_data.items():
            levels = data["levels"]

            # Near upper BB (potential short entry)
            pct_from_upper = levels.get("pct_from_bb_upper", 999)
            if abs(pct_from_upper) <= TRIGGERS.bb_proximity_pct:
                triggers.append(f"near_bb_upper_{tf_name}")

            # Near lower BB (potential bounce)
            pct_from_lower = levels.get("pct_from_bb_lower", 999)
            if abs(pct_from_lower) <= TRIGGERS.bb_proximity_pct:
                triggers.append(f"near_bb_lower_{tf_name}")

            # Near middle BB (key decision level)
            pct_from_mid = levels.get("pct_from_bb_middle", 999)
            if abs(pct_from_mid) <= TRIGGERS.bb_proximity_pct:
                triggers.append(f"near_bb_mid_{tf_name}")

        return triggers

    def _check_timeframe_alignment(self, tf_data: Dict) -> List[str]:
        """Check if multiple timeframes agree on direction"""
        triggers = []

        trends = {}
        for tf_name, data in tf_data.items():
            trends[tf_name] = data["trend"]

        # All bearish = strong short signal
        bearish_count = sum(1 for d in trends.values() if d == "downtrend")
        bullish_count = sum(1 for d in trends.values() if d == "uptrend")

        if bearish_count >= 3:
            triggers.append(f"multi_tf_bearish_alignment_{bearish_count}")
        elif bullish_count >= 3:
            triggers.append(f"multi_tf_bullish_alignment_{bullish_count}")

        # Conflicting signals on key timeframes (4H vs 1H)
        if "4h" in trends and "1h" in trends:
            if trends["4h"] != trends["1h"]:
                triggers.append("tf_conflict_4h_1h")

        return triggers

    def _is_4h_candle_close(self, pair: str) -> bool:
        """Check if a new 4H candle just closed"""
        candles = self.db.get_candles(pair, "4h", limit=2)
        if len(candles) < 2:
            return False

        latest_ts = candles[-1]["timestamp"]
        now = int(time.time())

        # If the latest candle timestamp is within the last 2 minutes
        # it means a new candle just formed
        return (now - latest_ts) < 120

    def _check_position_triggers(self, position: Dict, tf_data: Dict) -> List[str]:
        """Check conditions related to an open position"""
        triggers = []

        if not tf_data:
            return triggers

        # Get current price from shortest timeframe available
        for tf in ["15m", "1h", "4h"]:
            if tf in tf_data:
                current_price = tf_data[tf]["current_price"]
                break
        else:
            return triggers

        entry = position["entry_price"]
        direction = position["direction"]
        leverage = position["leverage"]
        size = position["size_usd"]

        # Calculate unrealized P&L
        if direction == "short":
            pnl = (entry - current_price) / entry * size * leverage
        else:
            pnl = (current_price - entry) / entry * size * leverage

        # P&L change trigger
        if abs(pnl) >= TRIGGERS.pnl_change_trigger:
            triggers.append(f"pnl_change_{pnl:.2f}")

        # Near stop loss
        if position["stop_loss"]:
            sl = position["stop_loss"]
            distance_to_sl = abs(current_price - sl)
            entry_to_sl = abs(entry - sl)
            if entry_to_sl > 0 and distance_to_sl / entry_to_sl < 0.3:
                triggers.append("position_near_stop")

        # Near take profit
        if position["take_profit"]:
            tp = position["take_profit"]
            distance_to_tp = abs(current_price - tp)
            entry_to_tp = abs(entry - tp)
            if entry_to_tp > 0 and distance_to_tp / entry_to_tp < 0.2:
                triggers.append("position_near_tp")

        # Time-based exit check
        if position.get("exit_before"):
            exit_time = datetime.fromisoformat(position["exit_before"])
            now = datetime.now(timezone.utc)
            minutes_remaining = (exit_time - now).total_seconds() / 60
            if minutes_remaining < 60:
                triggers.append(f"exit_time_approaching_{minutes_remaining:.0f}min")

        # Max duration check
        opened_at = datetime.fromisoformat(position["opened_at"])
        now = datetime.now(timezone.utc)
        hours_held = (now - opened_at).total_seconds() / 3600
        if hours_held >= RULES.max_position_duration_hours * 0.8:
            triggers.append(f"max_duration_approaching_{hours_held:.1f}h")

        return triggers

    def _check_orderbook_triggers(self, pair: str) -> List[str]:
        """Check order book imbalance changes"""
        triggers = []

        # Get last two snapshots
        # This would be populated by the price monitor
        # For now, we check if imbalance is significant
        # (Implementation depends on order book data availability)

        return triggers

    def scan_all_pairs(self) -> List[Tuple[str, List[str]]]:
        """
        Scan all trading pairs and return those that triggered.
        Returns list of (pair, reasons) tuples
        """
        triggered = []
        for pair in TRADING_PAIRS:
            should_call, reasons = self.should_call_claude(pair)
            if should_call:
                triggered.append((pair, reasons))

        # Sort by number of trigger reasons (most urgent first)
        triggered.sort(key=lambda x: len(x[1]), reverse=True)

        return triggered

    def get_market_summary(self, pair: str) -> Optional[Dict]:
        """
        Generate a compact market summary for a pair.
        Used as input context for Claude.
        """
        tf_data = self._gather_timeframe_data(pair)
        if not tf_data:
            return None

        summary = {
            "pair": pair,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "timeframes": {},
        }

        for tf_name, data in tf_data.items():
            ind = data["indicators"]
            trend = data["trend"]
            candles = data["candles"]

            # Last 5 candles OHLCV for context
            recent_candles = []
            for c in candles[-5:]:
                recent_candles.append({
                    "o": round(c["open"], 2),
                    "h": round(c["high"], 2),
                    "l": round(c["low"], 2),
                    "c": round(c["close"], 2),
                    "v": round(c["volume"], 0),
                })

            summary["timeframes"][tf_name] = {
                "current_price": data["current_price"],
                "rsi": ind.get("rsi"),
                "bb_upper": ind.get("bb_upper"),
                "bb_middle": ind.get("bb_middle"),
                "bb_lower": ind.get("bb_lower"),
                "ema_20": ind.get("ema_fast"),
                "ema_50": ind.get("ema_slow"),
                "trend": data.get("trend", "unknown"),
                "trend_strength": data.get("trend_strength", 0),
                "price_change_pct": data.get("price_change_pct", 0),
                "recent_candles": recent_candles,
                "levels": data["levels"],
            }

        # Add position info if exists
        position = self.db.get_open_position()
        if position:
            summary["open_position"] = {
                "pair": position["pair"],
                "direction": position["direction"],
                "entry_price": position["entry_price"],
                "stop_loss": position["stop_loss"],
                "take_profit": position["take_profit"],
                "leverage": position["leverage"],
                "opened_at": position["opened_at"],
                "exit_before": position.get("exit_before"),
            }
        else:
            summary["open_position"] = None

        # Add daily P&L
        summary["daily_pnl"] = self.db.get_daily_pnl()

        # Add recent trade stats
        summary["trade_stats"] = self.db.get_trade_stats()

        return summary
