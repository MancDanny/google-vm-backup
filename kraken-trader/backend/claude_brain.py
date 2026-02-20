"""
KrakenAI Trader — Claude Brain Module
Sends structured market data to Claude via Anthropic API
Parses JSON trade decisions and validates against safety rules
"""

import json
import logging
import time
from typing import Dict, Optional, Tuple
from datetime import datetime, timezone

from config import (
    ANTHROPIC_API_KEY, CLAUDE_MODEL, CLAUDE_MAX_TOKENS,
    CLAUDE_SYSTEM_PROMPT, RULES, CLAUDE_INPUT_COST, CLAUDE_OUTPUT_COST
)
from database import Database

logger = logging.getLogger(__name__)

# Import anthropic — will be installed on VM
try:
    import anthropic
except ImportError:
    logger.warning("anthropic package not installed. Claude brain will not function.")
    anthropic = None


def calculate_call_cost(input_tokens: int, output_tokens: int) -> float:
    """Calculate USD cost of a single Claude API call"""
    input_cost = (input_tokens / 1_000_000) * CLAUDE_INPUT_COST
    output_cost = (output_tokens / 1_000_000) * CLAUDE_OUTPUT_COST
    return round(input_cost + output_cost, 6)


class ClaudeBrain:
    def __init__(self, db: Database):
        self.db = db
        self.client = None
        self.total_tokens_used = 0
        self.total_cost_usd = 0.0
        self.session_calls = 0
        self._init_client()

    def _init_client(self):
        if anthropic and ANTHROPIC_API_KEY:
            self.client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
            logger.info("Anthropic client initialized")
        else:
            logger.warning("Anthropic client NOT initialized — check API key")

    def analyze(self, market_summary: Dict, trigger_reasons: list,
                balance_usd: float) -> Optional[Dict]:
        """
        Send market data to Claude and get trade decision.
        Returns validated trade decision dict or None.
        """
        if not self.client:
            logger.error("Claude client not available")
            return None

        # Build the prompt
        prompt = self._build_prompt(market_summary, trigger_reasons, balance_usd)

        try:
            # Call Claude API
            start_time = time.time()
            response = self.client.messages.create(
                model=CLAUDE_MODEL,
                max_tokens=CLAUDE_MAX_TOKENS,
                system=CLAUDE_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}]
            )
            elapsed = time.time() - start_time

            # Extract response text
            response_text = response.content[0].text
            input_tokens = response.usage.input_tokens
            output_tokens = response.usage.output_tokens
            tokens_used = input_tokens + output_tokens
            call_cost = calculate_call_cost(input_tokens, output_tokens)

            self.total_tokens_used += tokens_used
            self.total_cost_usd += call_cost
            self.session_calls += 1

            logger.info(
                f"Claude response in {elapsed:.1f}s | "
                f"{tokens_used} tokens | "
                f"${call_cost:.4f} this call | "
                f"${self.total_cost_usd:.4f} session total | "
                f"Model: {CLAUDE_MODEL}"
            )

            # Parse JSON response
            decision = self._parse_response(response_text)
            if not decision:
                logger.warning("Failed to parse Claude response")
                self._log_analysis(market_summary, trigger_reasons,
                                   response_text, None, tokens_used,
                                   input_tokens=input_tokens,
                                   output_tokens=output_tokens,
                                   cost_usd=call_cost)
                return None

            # Validate against safety rules
            validated, rejection_reason = self._validate_decision(
                decision, balance_usd)

            if not validated:
                logger.warning(f"Decision rejected: {rejection_reason}")
                decision["_rejected"] = True
                decision["_rejection_reason"] = rejection_reason

            # Log to database
            self._log_analysis(market_summary, trigger_reasons,
                               response_text, decision, tokens_used,
                               input_tokens=input_tokens,
                               output_tokens=output_tokens,
                               cost_usd=call_cost,
                               executed=validated)

            return decision if validated else None

        except anthropic.APIError as e:
            logger.error(f"Anthropic API error: {e}")
            return None
        except Exception as e:
            logger.error(f"Claude analysis error: {e}", exc_info=True)
            return None

    def _build_prompt(self, market_summary: Dict, trigger_reasons: list,
                      balance_usd: float) -> str:
        """Build structured prompt for Claude"""
        pair = market_summary["pair"]
        timestamp = market_summary["timestamp"]

        prompt_parts = [
            f"## Current Analysis Request",
            f"**Pair:** {pair}",
            f"**Time:** {timestamp}",
            f"**Available Balance:** ${balance_usd:.2f}",
            f"**Trigger Reasons:** {', '.join(trigger_reasons)}",
            "",
        ]

        # Add timeframe data
        for tf_name, tf_data in market_summary.get("timeframes", {}).items():
            prompt_parts.append(f"### {tf_name.upper()} Timeframe")
            prompt_parts.append(f"- **Price:** ${tf_data['current_price']:.2f}")
            prompt_parts.append(f"- **RSI:** {tf_data.get('rsi', 'N/A')}")

            if tf_data.get("bb_upper"):
                prompt_parts.append(
                    f"- **Bollinger Bands:** Upper ${tf_data['bb_upper']:.2f} | "
                    f"Mid ${tf_data['bb_middle']:.2f} | "
                    f"Lower ${tf_data['bb_lower']:.2f}")

            if tf_data.get("ema_20"):
                prompt_parts.append(f"- **EMA 20:** ${tf_data['ema_20']:.2f}")
            if tf_data.get("ema_50"):
                prompt_parts.append(f"- **EMA 50:** ${tf_data['ema_50']:.2f}")

            prompt_parts.append(
                f"- **Trend:** {tf_data['trend']} "
                f"(strength: {tf_data['trend_strength']}, "
                f"change: {tf_data['price_change_pct']:.2f}%)")

            # Key levels
            levels = tf_data.get("levels", {})
            if levels:
                level_strs = []
                for key, val in levels.items():
                    if isinstance(val, (int, float)):
                        level_strs.append(f"{key}: {val:.3f}%")
                if level_strs:
                    prompt_parts.append(f"- **Levels:** {', '.join(level_strs)}")

            # Recent candles
            candles = tf_data.get("recent_candles", [])
            if candles:
                prompt_parts.append("- **Last 5 candles (OHLCV):**")
                for c in candles:
                    color = "🟢" if c["c"] >= c["o"] else "🔴"
                    prompt_parts.append(
                        f"  {color} O:{c['o']} H:{c['h']} L:{c['l']} C:{c['c']} V:{c['v']}")

            prompt_parts.append("")

        # Open position info
        pos = market_summary.get("open_position")
        if pos:
            prompt_parts.append("### Open Position")
            prompt_parts.append(f"- **Pair:** {pos['pair']}")
            prompt_parts.append(f"- **Direction:** {pos['direction']}")
            prompt_parts.append(f"- **Entry:** ${pos['entry_price']:.2f}")
            prompt_parts.append(f"- **Stop Loss:** ${pos['stop_loss']:.2f}")
            prompt_parts.append(f"- **Take Profit:** ${pos['take_profit']:.2f}")
            prompt_parts.append(f"- **Leverage:** {pos['leverage']}x")
            prompt_parts.append(f"- **Opened:** {pos['opened_at']}")
            if pos.get("exit_before"):
                prompt_parts.append(f"- **Must exit before:** {pos['exit_before']}")
        else:
            prompt_parts.append("### No Open Position")

        # Daily performance
        daily = market_summary.get("daily_pnl", {})
        prompt_parts.append(f"\n### Today's Performance")
        prompt_parts.append(f"- **Daily P&L:** ${daily.get('total_pnl', 0):.2f}")
        prompt_parts.append(f"- **Trades today:** {daily.get('trade_count', 0)}")

        # Trade history stats
        stats = market_summary.get("trade_stats", {})
        if stats.get("total_trades", 0) > 0:
            prompt_parts.append(f"\n### Historical Performance")
            prompt_parts.append(f"- **Total trades:** {stats['total_trades']}")
            prompt_parts.append(f"- **Win rate:** {stats.get('win_rate', 0)}%")
            prompt_parts.append(f"- **Avg P&L:** ${stats.get('avg_pnl', 0):.2f}")

        prompt_parts.append(
            "\n**Respond with JSON only. "
            "Choose the best action based on the data above.**")

        return "\n".join(prompt_parts)

    def _parse_response(self, response_text: str) -> Optional[Dict]:
        """Parse Claude's JSON response"""
        try:
            # Try direct JSON parse
            return json.loads(response_text)
        except json.JSONDecodeError:
            pass

        # Try to extract JSON from markdown code blocks
        try:
            if "```json" in response_text:
                json_str = response_text.split("```json")[1].split("```")[0]
                return json.loads(json_str.strip())
            elif "```" in response_text:
                json_str = response_text.split("```")[1].split("```")[0]
                return json.loads(json_str.strip())
        except (json.JSONDecodeError, IndexError):
            pass

        # Try to find JSON object in text
        try:
            start = response_text.index("{")
            end = response_text.rindex("}") + 1
            return json.loads(response_text[start:end])
        except (ValueError, json.JSONDecodeError):
            pass

        logger.error(f"Could not parse JSON from: {response_text[:200]}")
        return None

    def _validate_decision(self, decision: Dict,
                           balance_usd: float) -> Tuple[bool, str]:
        """
        Validate Claude's decision against hardcoded safety rules.
        Returns (is_valid, rejection_reason)
        """
        action = decision.get("action", "")

        # No-trade actions are always valid
        if action in ["no_trade", "hold"]:
            return True, ""

        # Close position is always valid
        if action == "close_position":
            return True, ""

        # ── Validate new trade decisions ──────────────────────

        confidence = decision.get("confidence", 0)
        if confidence < RULES.min_claude_confidence:
            return False, f"Confidence {confidence} below minimum {RULES.min_claude_confidence}"

        leverage = decision.get("leverage", 1)
        direction = "short" if "short" in action else "long"

        # Leverage limits
        if direction == "short" and leverage > RULES.max_leverage_short:
            return False, f"Short leverage {leverage}x exceeds max {RULES.max_leverage_short}x"
        if direction == "long" and leverage > RULES.max_leverage_long:
            return False, f"Long leverage {leverage}x exceeds max {RULES.max_leverage_long}x"

        # Check R:R ratio
        entry = decision.get("entry_price", 0)
        sl = decision.get("stop_loss", 0)
        tp = decision.get("take_profit", 0)

        if entry and sl and tp:
            risk = abs(entry - sl)
            reward = abs(entry - tp)
            if risk > 0:
                rr = reward / risk
                if rr < RULES.min_rr_ratio:
                    return False, f"R:R {rr:.2f} below minimum {RULES.min_rr_ratio}"

        # Check max loss
        if entry and sl:
            risk_per_unit = abs(entry - sl)
            notional = balance_usd * leverage
            units = notional / entry if entry > 0 else 0
            potential_loss = risk_per_unit * units
            if potential_loss > RULES.max_loss_per_trade:
                return False, f"Potential loss ${potential_loss:.2f} exceeds max ${RULES.max_loss_per_trade}"

        # Check daily loss limit
        if self.db.check_daily_loss_limit(RULES.max_daily_loss):
            return False, "Daily loss limit already reached"

        # Check concurrent positions
        existing = self.db.get_open_position()
        if existing and action.startswith("place_"):
            return False, "Already have an open position"

        return True, ""

    def _log_analysis(self, market_summary: Dict, trigger_reasons: list,
                      response_text: str, decision: Optional[Dict],
                      tokens_used: int, input_tokens: int = 0,
                      output_tokens: int = 0, cost_usd: float = 0,
                      executed: bool = False):
        """Log Claude analysis to database"""
        pair = market_summary.get("pair", "unknown")
        action = decision.get("action", "parse_error") if decision else "parse_error"
        confidence = decision.get("confidence", 0) if decision else 0
        reasoning = decision.get("reasoning", "") if decision else "Failed to parse"

        self.db.log_claude_analysis(
            pair=pair,
            trigger_reason=", ".join(trigger_reasons),
            input_summary=json.dumps({
                tf: {
                    "price": d.get("current_price"),
                    "rsi": d.get("indicators", {}).get("rsi") if isinstance(d.get("indicators"), dict) else None,
                    "trend": d.get("trend", "unknown"),
                }
                for tf, d in market_summary.get("timeframes", {}).items()
            }),
            response_json=response_text,
            action=action,
            confidence=confidence,
            reasoning=reasoning,
            executed=executed,
            tokens_used=tokens_used,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=cost_usd,
            model=CLAUDE_MODEL,
        )

    def get_cost_summary(self) -> Dict:
        """Get cost summary for API/app display"""
        db_costs = self.db.get_total_api_cost()
        return {
            "session_calls": self.session_calls,
            "session_cost_usd": round(self.total_cost_usd, 4),
            "session_tokens": self.total_tokens_used,
            "all_time_calls": db_costs.get("total_calls", 0),
            "all_time_cost_usd": round(db_costs.get("total_cost", 0), 4),
            "avg_cost_per_call": round(db_costs.get("avg_cost_per_call", 0), 5),
            "model": CLAUDE_MODEL,
            "today_cost": round(
                self.db.get_total_api_cost(days=1).get("total_cost", 0), 4),
            "week_cost": round(
                self.db.get_total_api_cost(days=7).get("total_cost", 0), 4),
            "month_cost": round(
                self.db.get_total_api_cost(days=30).get("total_cost", 0), 4),
        }
