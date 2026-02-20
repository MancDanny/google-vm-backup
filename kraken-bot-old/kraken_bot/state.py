# state.py - Thread-safe state management with persistence
import json
import threading
import logging
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, List, Any

from config import CONFIG

logger = logging.getLogger(__name__)


class ThreadSafeState:
    """
    Thread-safe state manager with JSON persistence.
    
    Fixes from original:
    - Uses RLock for thread safety (allows reentrant locking)
    - Persists state to disk on every change
    - Loads state on startup (survives crashes)
    - Tracks pending orders separately from filled positions
    """
    
    def __init__(self, state_file: str):
        self._lock = threading.RLock()
        self._state_file = state_file
        self._state = {
            'balance': 0.0,
            'positions': [],          # Confirmed filled positions
            'trades': [],             # Closed trade history
            'total_pnl': 0.0,
            'bot_active': False,
            'last_check': None,
            'pending_orders': [],     # Orders awaiting fill confirmation
        }
        self._load_state()
    
    def _load_state(self):
        """Load state from file if exists"""
        try:
            if Path(self._state_file).exists():
                with open(self._state_file, 'r') as f:
                    saved = json.load(f)
                    # Merge saved state (preserve structure, don't overwrite defaults)
                    for key in ['positions', 'trades', 'total_pnl', 'pending_orders']:
                        if key in saved:
                            self._state[key] = saved[key]
                    logger.info(
                        f"Loaded state: {len(self._state['positions'])} positions, "
                        f"{len(self._state['trades'])} trades, "
                        f"P&L: ${self._state['total_pnl']:.2f}"
                    )
        except json.JSONDecodeError as e:
            logger.error(f"Corrupted state file: {e}")
        except Exception as e:
            logger.error(f"Failed to load state: {e}")
    
    def save(self):
        """Persist state to file atomically"""
        with self._lock:
            try:
                # Write to temp file first, then rename (atomic on most systems)
                temp_file = self._state_file + '.tmp'
                with open(temp_file, 'w') as f:
                    json.dump(self._state, f, indent=2, default=str)
                Path(temp_file).rename(self._state_file)
            except Exception as e:
                logger.error(f"Failed to save state: {e}")
    
    # -------------------------------------------------------------------------
    # Basic getters/setters
    # -------------------------------------------------------------------------
    def get(self, key: str, default=None):
        with self._lock:
            return self._state.get(key, default)
    
    def set(self, key: str, value):
        with self._lock:
            self._state[key] = value
            self.save()
    
    def get_all(self) -> dict:
        """Return a copy of entire state (for API endpoints)"""
        with self._lock:
            return self._state.copy()
    
    # -------------------------------------------------------------------------
    # Position management
    # -------------------------------------------------------------------------
    def add_position(self, position: dict):
        """Add a confirmed position"""
        with self._lock:
            self._state['positions'].append(position)
            self.save()
            logger.info(f"Position added: {position['pair']} {position['action']}")
    
    def remove_position(self, position: dict):
        """Remove a position by pair and entry_time"""
        with self._lock:
            before = len(self._state['positions'])
            self._state['positions'] = [
                p for p in self._state['positions'] 
                if not (p['pair'] == position['pair'] and 
                       p['entry_time'] == position['entry_time'])
            ]
            after = len(self._state['positions'])
            if before != after:
                self.save()
                logger.info(f"Position removed: {position['pair']}")
    
    def get_positions(self) -> list:
        """Get copy of positions list"""
        with self._lock:
            return self._state['positions'].copy()
    
    def update_position(self, pair: str, entry_time: str, updates: dict):
        """Update specific fields of a position"""
        with self._lock:
            for pos in self._state['positions']:
                if pos['pair'] == pair and pos['entry_time'] == entry_time:
                    pos.update(updates)
                    self.save()
                    break
    
    # -------------------------------------------------------------------------
    # Trade history
    # -------------------------------------------------------------------------
    def add_trade(self, trade: dict):
        """Add completed trade to history"""
        with self._lock:
            self._state['trades'].insert(0, trade)  # Most recent first
            self._state['trades'] = self._state['trades'][:100]  # Keep last 100
            self.save()
    
    def update_pnl(self, amount: float):
        """Update total P&L"""
        with self._lock:
            self._state['total_pnl'] += amount
            self.save()
    
    # -------------------------------------------------------------------------
    # Pending orders (NEW - fixes order confirmation issue)
    # -------------------------------------------------------------------------
    def add_pending_order(self, order: dict):
        """Add order awaiting fill confirmation"""
        with self._lock:
            self._state['pending_orders'].append(order)
            self.save()
            logger.info(f"Pending order added: {order.get('txid')} for {order.get('pair')}")
    
    def remove_pending_order(self, txid: str):
        """Remove pending order by transaction ID"""
        with self._lock:
            before = len(self._state['pending_orders'])
            self._state['pending_orders'] = [
                o for o in self._state['pending_orders'] 
                if o.get('txid') != txid
            ]
            if before != len(self._state['pending_orders']):
                self.save()
                logger.info(f"Pending order removed: {txid}")
    
    def get_pending_orders(self) -> list:
        """Get copy of pending orders list"""
        with self._lock:
            return self._state['pending_orders'].copy()
    
    def get_pending_order_by_txid(self, txid: str) -> Optional[dict]:
        """Get specific pending order"""
        with self._lock:
            for order in self._state['pending_orders']:
                if order.get('txid') == txid:
                    return order.copy()
            return None


# Global state instance
state = ThreadSafeState(CONFIG['STATE_FILE'])
