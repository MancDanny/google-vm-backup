"""
KrakenAI Trader — Database Module
SQLite storage for candles, trades, positions, and Claude analysis logs
"""

import sqlite3
import json
import time
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from contextlib import contextmanager

from config import DATABASE_PATH

import logging
logger = logging.getLogger(__name__)


class Database:
    def __init__(self, db_path: str = DATABASE_PATH):
        self.db_path = db_path
        self._init_db()

    @contextmanager
    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        with self._get_conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS candles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pair TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    timestamp INTEGER NOT NULL,
                    open REAL NOT NULL,
                    high REAL NOT NULL,
                    low REAL NOT NULL,
                    close REAL NOT NULL,
                    volume REAL NOT NULL,
                    UNIQUE(pair, timeframe, timestamp)
                );

                CREATE INDEX IF NOT EXISTS idx_candles_pair_tf_ts
                    ON candles(pair, timeframe, timestamp DESC);

                CREATE TABLE IF NOT EXISTS indicators (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pair TEXT NOT NULL,
                    timeframe TEXT NOT NULL,
                    timestamp INTEGER NOT NULL,
                    rsi REAL,
                    bb_upper REAL,
                    bb_middle REAL,
                    bb_lower REAL,
                    ema_fast REAL,
                    ema_slow REAL,
                    volume_ma REAL,
                    UNIQUE(pair, timeframe, timestamp)
                );

                CREATE INDEX IF NOT EXISTS idx_indicators_pair_tf_ts
                    ON indicators(pair, timeframe, timestamp DESC);

                CREATE TABLE IF NOT EXISTS positions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pair TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    stop_loss REAL,
                    take_profit REAL,
                    leverage INTEGER DEFAULT 1,
                    size_usd REAL NOT NULL,
                    status TEXT DEFAULT 'open',
                    opened_at TEXT NOT NULL,
                    closed_at TEXT,
                    close_price REAL,
                    pnl REAL,
                    close_reason TEXT,
                    kraken_order_id TEXT,
                    exit_before TEXT
                );

                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pair TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    entry_price REAL NOT NULL,
                    close_price REAL NOT NULL,
                    leverage INTEGER DEFAULT 1,
                    size_usd REAL NOT NULL,
                    pnl REAL NOT NULL,
                    fees REAL DEFAULT 0,
                    opened_at TEXT NOT NULL,
                    closed_at TEXT NOT NULL,
                    duration_minutes REAL,
                    close_reason TEXT,
                    claude_confidence REAL
                );

                CREATE TABLE IF NOT EXISTS claude_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    pair TEXT,
                    trigger_reason TEXT,
                    input_summary TEXT,
                    response_json TEXT,
                    action TEXT,
                    confidence REAL,
                    reasoning TEXT,
                    executed INTEGER DEFAULT 0,
                    tokens_used INTEGER DEFAULT 0,
                    input_tokens INTEGER DEFAULT 0,
                    output_tokens INTEGER DEFAULT 0,
                    cost_usd REAL DEFAULT 0,
                    model TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS daily_pnl (
                    date TEXT PRIMARY KEY,
                    total_pnl REAL DEFAULT 0,
                    trade_count INTEGER DEFAULT 0,
                    win_count INTEGER DEFAULT 0,
                    loss_count INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS orderbook_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pair TEXT NOT NULL,
                    timestamp INTEGER NOT NULL,
                    bid_wall_price REAL,
                    bid_wall_size REAL,
                    ask_wall_price REAL,
                    ask_wall_size REAL,
                    imbalance_ratio REAL
                );
            """)

    # ── Candle Operations ────────────────────────────────────

    def upsert_candle(self, pair: str, timeframe: str, timestamp: int,
                      o: float, h: float, l: float, c: float, v: float):
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO candles (pair, timeframe, timestamp, open, high, low, close, volume)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(pair, timeframe, timestamp)
                DO UPDATE SET high=MAX(high, ?), low=MIN(low, ?), close=?, volume=?
            """, (pair, timeframe, timestamp, o, h, l, c, v, h, l, c, v))

    def upsert_candles_batch(self, pair: str, timeframe: str, candles: List[tuple]):
        """candles: list of (timestamp, open, high, low, close, volume)"""
        with self._get_conn() as conn:
            conn.executemany("""
                INSERT INTO candles (pair, timeframe, timestamp, open, high, low, close, volume)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(pair, timeframe, timestamp)
                DO UPDATE SET open=?, high=?, low=?, close=?, volume=?
            """, [(pair, timeframe, ts, o, h, l, c, v, o, h, l, c, v)
                  for ts, o, h, l, c, v in candles])

    def get_candles(self, pair: str, timeframe: str, limit: int = 200) -> List[Dict]:
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT timestamp, open, high, low, close, volume
                FROM candles
                WHERE pair = ? AND timeframe = ?
                ORDER BY timestamp DESC
                LIMIT ?
            """, (pair, timeframe, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def get_latest_candle(self, pair: str, timeframe: str) -> Optional[Dict]:
        with self._get_conn() as conn:
            row = conn.execute("""
                SELECT timestamp, open, high, low, close, volume
                FROM candles
                WHERE pair = ? AND timeframe = ?
                ORDER BY timestamp DESC
                LIMIT 1
            """, (pair, timeframe)).fetchone()
        return dict(row) if row else None

    # ── Indicator Operations ─────────────────────────────────

    def upsert_indicators(self, pair: str, timeframe: str, timestamp: int,
                          rsi: float = None, bb_upper: float = None,
                          bb_middle: float = None, bb_lower: float = None,
                          ema_fast: float = None, ema_slow: float = None,
                          volume_ma: float = None):
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO indicators (pair, timeframe, timestamp, rsi,
                    bb_upper, bb_middle, bb_lower, ema_fast, ema_slow, volume_ma)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(pair, timeframe, timestamp)
                DO UPDATE SET rsi=?, bb_upper=?, bb_middle=?, bb_lower=?,
                    ema_fast=?, ema_slow=?, volume_ma=?
            """, (pair, timeframe, timestamp, rsi, bb_upper, bb_middle,
                  bb_lower, ema_fast, ema_slow, volume_ma,
                  rsi, bb_upper, bb_middle, bb_lower, ema_fast, ema_slow, volume_ma))

    def get_latest_indicators(self, pair: str, timeframe: str) -> Optional[Dict]:
        with self._get_conn() as conn:
            row = conn.execute("""
                SELECT * FROM indicators
                WHERE pair = ? AND timeframe = ?
                ORDER BY timestamp DESC
                LIMIT 1
            """, (pair, timeframe)).fetchone()
        return dict(row) if row else None

    def get_indicators_history(self, pair: str, timeframe: str, limit: int = 50) -> List[Dict]:
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM indicators
                WHERE pair = ? AND timeframe = ?
                ORDER BY timestamp DESC
                LIMIT ?
            """, (pair, timeframe, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]

    # ── Position Operations ──────────────────────────────────

    def open_position(self, pair: str, direction: str, entry_price: float,
                      stop_loss: float, take_profit: float, leverage: int,
                      size_usd: float, kraken_order_id: str = None,
                      exit_before: str = None, status: str = "open") -> int:
        with self._get_conn() as conn:
            cursor = conn.execute("""
                INSERT INTO positions (pair, direction, entry_price, stop_loss,
                    take_profit, leverage, size_usd, status, opened_at,
                    kraken_order_id, exit_before)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (pair, direction, entry_price, stop_loss, take_profit,
                  leverage, size_usd, status,
                  datetime.now(timezone.utc).isoformat(),
                  kraken_order_id, exit_before))
            return cursor.lastrowid

    def close_position(self, position_id: int, close_price: float,
                       pnl: float, close_reason: str):
        with self._get_conn() as conn:
            conn.execute("""
                UPDATE positions
                SET status = 'closed', closed_at = ?, close_price = ?,
                    pnl = ?, close_reason = ?
                WHERE id = ?
            """, (datetime.now(timezone.utc).isoformat(),
                  close_price, pnl, close_reason, position_id))

    def get_open_position(self) -> Optional[Dict]:
        with self._get_conn() as conn:
            row = conn.execute("""
                SELECT * FROM positions WHERE status IN ('open', 'pending')
                ORDER BY opened_at DESC LIMIT 1
            """).fetchone()
        return dict(row) if row else None

    def update_position_status(self, position_id: int, status: str):
        """Update position status (pending -> open, open -> closed, etc.)"""
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE positions SET status = ? WHERE id = ?",
                (status, position_id))
        logger.info(f"Position {position_id} status -> {status}")

    def get_all_positions(self, limit: int = 50) -> List[Dict]:
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM positions
                ORDER BY opened_at DESC LIMIT ?
            """, (limit,)).fetchall()
        return [dict(r) for r in rows]

    # ── Trade History ────────────────────────────────────────

    def log_trade(self, pair: str, direction: str, entry_price: float,
                  close_price: float, leverage: int, size_usd: float,
                  pnl: float, fees: float, opened_at: str, closed_at: str,
                  duration_minutes: float, close_reason: str,
                  claude_confidence: float = None):
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO trades (pair, direction, entry_price, close_price,
                    leverage, size_usd, pnl, fees, opened_at, closed_at,
                    duration_minutes, close_reason, claude_confidence)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (pair, direction, entry_price, close_price, leverage,
                  size_usd, pnl, fees, opened_at, closed_at,
                  duration_minutes, close_reason, claude_confidence))

    def get_trade_history(self, limit: int = 50, pair: str = None) -> List[Dict]:
        with self._get_conn() as conn:
            if pair:
                rows = conn.execute("""
                    SELECT * FROM trades WHERE pair = ?
                    ORDER BY closed_at DESC LIMIT ?
                """, (pair, limit)).fetchall()
            else:
                rows = conn.execute("""
                    SELECT * FROM trades
                    ORDER BY closed_at DESC LIMIT ?
                """, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def get_trade_stats(self) -> Dict:
        with self._get_conn() as conn:
            row = conn.execute("""
                SELECT
                    COUNT(*) as total_trades,
                    SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as wins,
                    SUM(CASE WHEN pnl <= 0 THEN 1 ELSE 0 END) as losses,
                    SUM(pnl) as total_pnl,
                    AVG(pnl) as avg_pnl,
                    MAX(pnl) as best_trade,
                    MIN(pnl) as worst_trade,
                    AVG(duration_minutes) as avg_duration_min
                FROM trades
            """).fetchone()
        stats = dict(row) if row else {}
        if stats.get("total_trades", 0) > 0:
            stats["win_rate"] = round(stats["wins"] / stats["total_trades"] * 100, 1)
        else:
            stats["win_rate"] = 0
        return stats

    # ── Daily P&L ────────────────────────────────────────────

    def update_daily_pnl(self, pnl: float, won: bool):
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO daily_pnl (date, total_pnl, trade_count, win_count, loss_count)
                VALUES (?, ?, 1, ?, ?)
                ON CONFLICT(date)
                DO UPDATE SET
                    total_pnl = total_pnl + ?,
                    trade_count = trade_count + 1,
                    win_count = win_count + ?,
                    loss_count = loss_count + ?
            """, (today, pnl, 1 if won else 0, 0 if won else 1,
                  pnl, 1 if won else 0, 0 if won else 1))

    def get_daily_pnl(self, date: str = None) -> Optional[Dict]:
        if date is None:
            date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with self._get_conn() as conn:
            row = conn.execute("""
                SELECT * FROM daily_pnl WHERE date = ?
            """, (date,)).fetchone()
        return dict(row) if row else {"date": date, "total_pnl": 0, "trade_count": 0}

    def check_daily_loss_limit(self, max_loss: float) -> bool:
        """Returns True if daily loss limit has been reached"""
        daily = self.get_daily_pnl()
        return daily["total_pnl"] <= -abs(max_loss)

    # ── Claude Logs ──────────────────────────────────────────

    def log_claude_analysis(self, pair: str, trigger_reason: str,
                            input_summary: str, response_json: str,
                            action: str, confidence: float, reasoning: str,
                            executed: bool = False, tokens_used: int = 0,
                            input_tokens: int = 0, output_tokens: int = 0,
                            cost_usd: float = 0, model: str = "") -> int:
        with self._get_conn() as conn:
            cursor = conn.execute("""
                INSERT INTO claude_logs (timestamp, pair, trigger_reason,
                    input_summary, response_json, action, confidence,
                    reasoning, executed, tokens_used, input_tokens,
                    output_tokens, cost_usd, model)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (datetime.now(timezone.utc).isoformat(), pair,
                  trigger_reason, input_summary, response_json,
                  action, confidence, reasoning,
                  1 if executed else 0, tokens_used,
                  input_tokens, output_tokens, cost_usd, model))
            return cursor.lastrowid

    def get_total_api_cost(self, days: int = None) -> Dict:
        """Get total API cost, optionally filtered by days"""
        with self._get_conn() as conn:
            if days:
                cutoff = datetime.now(timezone.utc).isoformat()[:10]
                rows = conn.execute("""
                    SELECT
                        COUNT(*) as total_calls,
                        SUM(cost_usd) as total_cost,
                        SUM(input_tokens) as total_input_tokens,
                        SUM(output_tokens) as total_output_tokens,
                        AVG(cost_usd) as avg_cost_per_call
                    FROM claude_logs
                    WHERE timestamp >= date(?, '-' || ? || ' days')
                """, (cutoff, days)).fetchone()
            else:
                rows = conn.execute("""
                    SELECT
                        COUNT(*) as total_calls,
                        SUM(cost_usd) as total_cost,
                        SUM(input_tokens) as total_input_tokens,
                        SUM(output_tokens) as total_output_tokens,
                        AVG(cost_usd) as avg_cost_per_call
                    FROM claude_logs
                """).fetchone()
        result = dict(rows) if rows else {}
        # Handle None values
        for key in result:
            if result[key] is None:
                result[key] = 0
        return result

    def get_claude_logs(self, limit: int = 20) -> List[Dict]:
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT * FROM claude_logs
                ORDER BY timestamp DESC LIMIT ?
            """, (limit,)).fetchall()
        return [dict(r) for r in rows]

    # ── Order Book Snapshots ─────────────────────────────────

    def log_orderbook(self, pair: str, bid_wall_price: float,
                      bid_wall_size: float, ask_wall_price: float,
                      ask_wall_size: float, imbalance_ratio: float):
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO orderbook_snapshots
                    (pair, timestamp, bid_wall_price, bid_wall_size,
                     ask_wall_price, ask_wall_size, imbalance_ratio)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (pair, int(time.time()), bid_wall_price, bid_wall_size,
                  ask_wall_price, ask_wall_size, imbalance_ratio))

    # ── Cleanup ──────────────────────────────────────────────

    def cleanup_old_candles(self, max_age_days: int = 30):
        cutoff = int(time.time()) - (max_age_days * 86400)
        with self._get_conn() as conn:
            conn.execute("DELETE FROM candles WHERE timestamp < ?", (cutoff,))
            conn.execute("DELETE FROM indicators WHERE timestamp < ?", (cutoff,))
            conn.execute("DELETE FROM orderbook_snapshots WHERE timestamp < ?", (cutoff,))
