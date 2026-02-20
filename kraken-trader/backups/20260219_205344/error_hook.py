"""
KrakenAI Error Hook
===================
Monitors for errors and triggers the admin agent automatically.
Import this in main.py to enable auto-healing.
"""

import logging
import threading
import time
from typing import Optional

logger = logging.getLogger(__name__)

# Circular import guard — these are set by main.py at startup
_agent_runner = None
_telegram_send = None

def init_error_hook(agent_runner, telegram_send):
    """Call this from main.py startup to wire up the hooks."""
    global _agent_runner, _telegram_send
    _agent_runner = agent_runner
    _telegram_send = telegram_send
    logger.info("Error hook initialised")


def trigger_agent_on_error(error: str, context: str = ""):
    """
    Called when a serious error occurs.
    Notifies Dan and runs the admin agent to diagnose/fix.
    """
    if not _agent_runner or not _telegram_send:
        return

    _telegram_send(f"🚨 *Auto-healing triggered*\n\nError: `{error[:300]}`")

    task = (
        f"The trading bot has encountered an error and needs diagnosis.\n\n"
        f"Error: {error}\n"
        f"Context: {context}\n\n"
        f"Please: 1) Read the recent logs, 2) Identify the root cause, "
        f"3) Fix it if possible, 4) Restart the service, 5) Verify it's working."
    )

    def run():
        try:
            result = _agent_runner(task, callback=_telegram_send)
            if result:
                _telegram_send(f"🔧 *Auto-fix complete:*\n{result[:2000]}")
        except Exception as e:
            _telegram_send(f"❌ Auto-fix failed: {e}")

    threading.Thread(target=run, daemon=True).start()
