"""
KrakenAI Telegram Bot
=====================
Handles incoming messages from Dan and sends trade/error notifications.
Runs as a separate thread alongside the trading bot.
"""

import os
import json
import time
import logging
import threading
import urllib.request
import urllib.parse
from typing import Optional, Callable

logger = logging.getLogger(__name__)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"


def send_message(text: str, parse_mode: str = "Markdown") -> bool:
    """Send a message to Dan's Telegram."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        logger.warning("Telegram not configured")
        return False

    try:
        payload = json.dumps({
            "chat_id": TELEGRAM_CHAT_ID,
            "text": text[:4096],  # Telegram max length
            "parse_mode": parse_mode
        }).encode()

        req = urllib.request.Request(
            f"{TELEGRAM_API}/sendMessage",
            data=payload,
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception as e:
        logger.error(f"Telegram send failed: {e}")
        return False


def send_trade_notification(action: str, pair: str, entry: float,
                             sl: float, tp: float, reasoning: str,
                             confidence: float):
    """Send a trade execution notification."""
    icon = "📈" if "long" in action else "📉"
    direction = "LONG" if "long" in action else "SHORT"

    msg = (
        f"{icon} *New Trade Executed*\n\n"
        f"*Pair:* {pair}\n"
        f"*Direction:* {direction}\n"
        f"*Entry:* ${entry:.4f}\n"
        f"*Stop Loss:* ${sl:.4f}\n"
        f"*Take Profit:* ${tp:.4f}\n"
        f"*Confidence:* {confidence:.0%}\n\n"
        f"*Reasoning:*\n{reasoning}"
    )
    send_message(msg)


def send_error_notification(error: str, context: str = ""):
    """Send an error alert."""
    msg = (
        f"⚠️ *Bot Error*\n\n"
        f"`{error[:500]}`"
    )
    if context:
        msg += f"\n\n*Context:* {context[:200]}"
    send_message(msg)


def send_pnl_notification(pnl: float, reason: str, pair: str,
                           entry: float, close_price: float):
    """Send a trade close notification."""
    icon = "✅" if pnl > 0 else "❌"
    msg = (
        f"{icon} *Position Closed*\n\n"
        f"*Pair:* {pair}\n"
        f"*Entry:* ${entry:.4f}\n"
        f"*Close:* ${close_price:.4f}\n"
        f"*P&L:* ${pnl:+.2f}\n"
        f"*Reason:* {reason}"
    )
    send_message(msg)


# ── Incoming message handler ──────────────────────────────────────────────────

class TelegramPoller:
    """
    Polls Telegram for incoming messages and routes them to the admin agent.
    """

    def __init__(self, agent_runner: Callable):
        self.agent_runner = agent_runner  # function(task: str, callback) -> str
        self.offset = 0
        self.running = False
        self._thread = None

    def start(self):
        self.running = True
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()
        logger.info("Telegram poller started")
        send_message("🟢 *KrakenAI Bot Online*\n\nSend me any message to interact with the admin agent.\n\nExamples:\n• `status` — bot health check\n• `logs` — last 50 log lines\n• `cancel all orders`\n• `why did the bot stop?`\n• `adjust max loss to $15`")

    def stop(self):
        self.running = False
        send_message("🔴 *KrakenAI Bot Offline*")

    def _poll_loop(self):
        while self.running:
            try:
                updates = self._get_updates()
                for update in updates:
                    self._handle_update(update)
            except Exception as e:
                logger.error(f"Telegram poll error: {e}")
            time.sleep(2)

    def _get_updates(self) -> list:
        url = f"{TELEGRAM_API}/getUpdates?offset={self.offset}&timeout=10"
        try:
            with urllib.request.urlopen(url, timeout=15) as r:
                data = json.loads(r.read())
            updates = data.get("result", [])
            if updates:
                self.offset = updates[-1]["update_id"] + 1
            return updates
        except Exception:
            return []

    def _handle_update(self, update: dict):
        message = update.get("message", {})
        chat_id = str(message.get("chat", {}).get("id", ""))
        text = message.get("text", "").strip()

        # Only respond to Dan's chat
        if chat_id != TELEGRAM_CHAT_ID:
            return

        if not text:
            return

        logger.info(f"Telegram message: {text}")

        # Quick commands
        if text.lower() in ["status", "/status"]:
            task = "Get the bot status and last 20 log lines. Give me a concise health summary."
        elif text.lower() in ["logs", "/logs"]:
            task = "Get the last 50 log lines and summarise what's happening."
        elif text.lower() in ["orders", "/orders"]:
            task = "Get all open Kraken orders and positions. List them clearly."
        elif text.lower() in ["stop", "/stop"]:
            task = "Stop the kraken-trader service safely."
        elif text.lower() in ["restart", "/restart"]:
            task = "Restart the kraken-trader service."
        elif text.lower() in ["pnl", "/pnl"]:
            task = "Check the bot status API and report today's P&L and trade history."
        else:
            # Send natural language task to agent
            task = text

        # Run agent in background thread so we don't block polling
        def run():
            try:
                send_message(f"⏳ Working on it...")
                result = self.agent_runner(task, callback=send_message)
                if result and result != "Done.":
                    send_message(f"📋 *Result:*\n{result[:3000]}")
            except Exception as e:
                send_message(f"❌ Agent error: {e}")

        threading.Thread(target=run, daemon=True).start()
