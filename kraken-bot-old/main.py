#!/usr/bin/env python3
# main.py - Kraken Spot Margin Bot entry point
"""
Kraken Spot Margin Bot - Gemini Strategy (Refactored)

A mean reversion trading bot using:
- Bollinger Bands (price at extremes)
- RSI with Wilder smoothing (oversold/overbought)
- ADX (low = ranging market = mean reversion works)

SETUP:
1. Set environment variables:
   export KRAKEN_API_KEY='your_key'
   export KRAKEN_API_SECRET='your_secret'
   export EMAIL_FROM='your@gmail.com'
   export EMAIL_PASSWORD='your_app_password'
   export EMAIL_TO='your@gmail.com'

2. Install dependencies:
   pip install flask requests

3. Run:
   python main.py

IMPROVEMENTS OVER ORIGINAL:
- Environment variables for credentials (never hardcode!)
- Thread-safe state with persistence (survives crashes)
- Order fill confirmation before tracking positions
- Correct RSI/ADX indicator implementations (Wilder smoothing)
- Rate limiting for Kraken API
- Async email notifications (non-blocking)
- Signal ranking (best signal wins, not first found)
- Time-based candle counting (not loop iterations)
- Proper logging instead of print statements
"""

import time
import logging
import threading
from datetime import datetime

# Configure logging FIRST
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
    handlers=[
        logging.FileHandler('kraken_bot.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# Now import our modules
from config import CONFIG, validate_config, print_config
from state import state
from kraken_api import get_account_balance
from trading import (
    process_pending_orders, 
    check_and_close_positions,
    get_ranked_signals,
    open_position,
    sync_with_kraken
)
from notifications import start_email_worker, notify_bot_stopped
from dashboard import start_dashboard


def trading_loop():
    """
    Main trading loop.
    
    Runs while state['bot_active'] is True.
    Checks positions, processes orders, looks for new entries.
    """
    logger.info("Trading loop started")
    logger.info(f"Starting balance: ${state.get('balance', 0):.2f}")
    
    iteration = 0
    
    while state.get('bot_active'):
        try:
            iteration += 1
            
            # Update balance
            balance = get_account_balance()
            state.set('balance', balance)
            state.set('last_check', datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            
            # Check account stop-loss
            if balance < CONFIG['ACCOUNT_STOP_BALANCE']:
                logger.warning(
                    f"Account balance ${balance:.2f} below "
                    f"${CONFIG['ACCOUNT_STOP_BALANCE']} - STOPPING"
                )
                notify_bot_stopped(
                    f"Balance below ${CONFIG['ACCOUNT_STOP_BALANCE']}", 
                    balance, 
                    state.get('total_pnl', 0)
                )
                state.set('bot_active', False)
                break
            
            # Process any pending orders (confirm fills)
            process_pending_orders()
            
            # Check existing positions for exit conditions
            check_and_close_positions()
            
            # Periodic sync with Kraken (every 10 iterations)
            if iteration % 10 == 0:
                sync_with_kraken()
            
            # Look for new entries if we have capacity
            positions = state.get_positions()
            pending = state.get_pending_orders()
            total_exposure = len(positions) + len(pending)
            
            if total_exposure < CONFIG['MAX_POSITIONS']:
                # Get ranked signals (best first)
                signals = get_ranked_signals()
                
                if signals:
                    best = signals[0]
                    logger.info(f"Signal found: {best['reason']}")
                    open_position(best['pair'], best)
            
            # Sleep interval: check multiple times per candle
            sleep_time = (CONFIG['TIMEFRAME'] * 60) / CONFIG['CHECK_INTERVAL_DIVISOR']
            time.sleep(sleep_time)
            
        except KeyboardInterrupt:
            logger.info("Keyboard interrupt received")
            state.set('bot_active', False)
            break
            
        except Exception as e:
            logger.error(f"Error in trading loop: {e}", exc_info=True)
            time.sleep(60)  # Back off on error
    
    logger.info("Trading loop stopped")


def start_trading_loop():
    """Start trading loop in background thread"""
    thread = threading.Thread(target=trading_loop, daemon=True, name="TradingLoop")
    thread.start()


def main():
    """Main entry point"""
    print("=" * 60)
    print("KRAKEN SPOT MARGIN BOT - GEMINI STRATEGY")
    print("=" * 60)
    print_config()
    print("=" * 60)
    
    # Validate credentials
    issues = validate_config()
    if issues:
        print("\n⚠️  CONFIGURATION ISSUES:")
        for issue in issues:
            print(f"   - {issue}")
        print("\nSet environment variables:")
        print("   export KRAKEN_API_KEY='your_key'")
        print("   export KRAKEN_API_SECRET='your_secret'")
        print("   export EMAIL_FROM='your@gmail.com'")
        print("   export EMAIL_PASSWORD='your_app_password'")
        print("   export EMAIL_TO='your@gmail.com'")
        print("\nBot will start but cannot trade without API credentials.\n")
    else:
        # Get initial balance
        balance = get_account_balance()
        state.set('balance', balance)
        print(f"\n💰 Current balance: ${balance:.2f}")
    
    print(f"\n📊 Dashboard: http://localhost:5000")
    print(f"📁 State file: {CONFIG['STATE_FILE']}")
    print(f"📝 Log file: kraken_bot.log")
    print("\nPress Ctrl+C to stop\n")
    
    # Start background services
    start_email_worker()
    start_dashboard()
    
    # Give Flask time to start
    time.sleep(1)
    
    # Keep main thread alive
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n\n🛑 Shutting down...")
        state.set('bot_active', False)
        print(f"💾 State saved to {CONFIG['STATE_FILE']}")
        print("Goodbye!")


if __name__ == '__main__':
    main()
