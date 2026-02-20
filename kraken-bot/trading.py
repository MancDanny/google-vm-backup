# trading.py - Trading logic and order management
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, List

from config import CONFIG
from state import state
from kraken_api import (
    get_ohlc_data, get_ticker_price, get_asset_info, get_account_balance,
    place_market_order, place_limit_order, query_orders, cancel_order,
    get_open_positions
)
from indicators import (
    calculate_bollinger_bands, calculate_rsi_wilder, 
    calculate_adx, calculate_atr, calculate_macd, calculate_ema_value
)
from notifications import notify_position_opened, notify_position_closed

logger = logging.getLogger(__name__)


# =============================================================================
# Signal Analysis
# =============================================================================

def analyze_signal(pair: str) -> Optional[dict]:
    """
    Analyze a pair for entry signals using DUAL STRATEGY:
    
    1. Mean Reversion (ADX < 25): Trade against extremes
       - LONG: Price at lower BB, RSI < 30
       - SHORT: Price at upper BB, RSI > 70
       
    2. Trend Following (ADX >= 25): Trade with the trend
       - LONG: Price > EMA50, MACD histogram > 0, RSI 50-70
       - SHORT: Price < EMA50, MACD histogram < 0, RSI 30-50
    
    Returns signal dict or None if no signal.
    """
    candles = get_ohlc_data(pair, CONFIG['TIMEFRAME'])
    
    if not candles or len(candles) < 100:
        logger.debug(f"{pair}: Insufficient candle data")
        return None
    
    closes = [float(c[4]) for c in candles]
    current_price = closes[-1]
    
    # Calculate all indicators
    bb_upper, bb_middle, bb_lower = calculate_bollinger_bands(
        closes, CONFIG['BB_PERIOD'], CONFIG['BB_STD']
    )
    rsi = calculate_rsi_wilder(closes, CONFIG['RSI_PERIOD'])
    adx = calculate_adx(candles, CONFIG['ADX_PERIOD'])
    atr = calculate_atr(candles, CONFIG['ATR_PERIOD'])
    ema_50 = calculate_ema_value(closes, 50)
    macd_line, macd_signal, macd_histogram = calculate_macd(closes, 12, 26, 9)
    
    if None in [bb_upper, bb_middle, bb_lower, atr, ema_50]:
        return None
    
    if macd_histogram is None:
        return None
    
    # Determine which strategy to use based on ADX
    if adx < CONFIG['ADX_THRESHOLD']:
        # =====================================================================
        # MEAN REVERSION STRATEGY (ranging market)
        # =====================================================================
        strategy = "MEAN_REVERSION"
        
        # LONG: Price at lower BB, oversold RSI
        if current_price <= bb_lower and rsi < CONFIG['RSI_OVERSOLD']:
            score = (CONFIG['RSI_OVERSOLD'] - rsi) + (CONFIG['ADX_THRESHOLD'] - adx)
            return {
                'action': 'LONG',
                'strategy': strategy,
                'price': current_price,
                'bb_middle': bb_middle,
                'atr': atr,
                'rsi': rsi,
                'adx': adx,
                'score': score,
                'take_profit': bb_middle,  # Target middle BB
                'stop_loss': current_price - (atr * CONFIG['ATR_STOP_MULTIPLIER']),
                'reason': f'LONG [MeanRev]: Price=${current_price:.4f} at Lower BB, RSI={rsi:.1f}, ADX={adx:.1f}'
            }
        
        # SHORT: Price at upper BB, overbought RSI
        if current_price >= bb_upper and rsi > CONFIG['RSI_OVERBOUGHT']:
            score = (rsi - CONFIG['RSI_OVERBOUGHT']) + (CONFIG['ADX_THRESHOLD'] - adx)
            return {
                'action': 'SHORT',
                'strategy': strategy,
                'price': current_price,
                'bb_middle': bb_middle,
                'atr': atr,
                'rsi': rsi,
                'adx': adx,
                'score': score,
                'take_profit': bb_middle,  # Target middle BB
                'stop_loss': current_price + (atr * CONFIG['ATR_STOP_MULTIPLIER']),
                'reason': f'SHORT [MeanRev]: Price=${current_price:.4f} at Upper BB, RSI={rsi:.1f}, ADX={adx:.1f}'
            }
    
    else:
        # =====================================================================
        # TREND FOLLOWING STRATEGY (trending market)
        # =====================================================================
        strategy = "TREND_FOLLOW"
        
        # LONG: Price > EMA50, MACD positive, RSI 45-70
        if (current_price > ema_50 and 
            macd_histogram > 0 and 
            45 <= rsi <= 70):
            
            score = (adx - CONFIG['ADX_THRESHOLD']) + macd_histogram * 1000 + (rsi - 50)
            stop_loss = current_price - (atr * 1.0)  # 1x ATR stop
            take_profit = current_price + (atr * 2.0)  # 2x ATR target (2:1 R/R)
            
            return {
                'action': 'LONG',
                'strategy': strategy,
                'price': current_price,
                'bb_middle': bb_middle,  # Keep for compatibility
                'atr': atr,
                'rsi': rsi,
                'adx': adx,
                'ema_50': ema_50,
                'macd_histogram': macd_histogram,
                'score': score,
                'take_profit': take_profit,
                'stop_loss': stop_loss,
                'reason': f'LONG [Trend]: Price=${current_price:.4f} > EMA50, MACD+, RSI={rsi:.1f}, ADX={adx:.1f}'
            }
        
        # SHORT: Price < EMA50, MACD negative, RSI 30-55
        if (current_price < ema_50 and 
            macd_histogram < 0 and 
            30 <= rsi <= 55):
            
            score = (adx - CONFIG['ADX_THRESHOLD']) + abs(macd_histogram) * 1000 + (50 - rsi)
            stop_loss = current_price + (atr * 1.0)  # 1x ATR stop
            take_profit = current_price - (atr * 2.0)  # 2x ATR target (2:1 R/R)
            
            return {
                'action': 'SHORT',
                'strategy': strategy,
                'price': current_price,
                'bb_middle': bb_middle,
                'atr': atr,
                'rsi': rsi,
                'adx': adx,
                'ema_50': ema_50,
                'macd_histogram': macd_histogram,
                'score': score,
                'take_profit': take_profit,
                'stop_loss': stop_loss,
                'reason': f'SHORT [Trend]: Price=${current_price:.4f} < EMA50, MACD-, RSI={rsi:.1f}, ADX={adx:.1f}'
            }
    
    return None


def get_ranked_signals() -> list:
    """
    Get all valid signals ranked by score.
    
    This fixes the original issue of always taking the first pair
    that has a signal. Now we rank signals and take the best one.
    """
    signals = []
    current_positions = state.get_positions()
    
    for pair in CONFIG['PAIRS']:
        # Skip if already have position in this pair
        if any(p['pair'] == pair for p in current_positions):
            continue
        
        signal = analyze_signal(pair)
        if signal:
            signal['pair'] = pair
            signals.append(signal)
    
    # Sort by score (highest first = most extreme conditions)
    signals.sort(key=lambda x: x.get('score', 0), reverse=True)
    
    return signals


# =============================================================================
# Order Management
# =============================================================================

def preflight_check(pair: str, target_usd: float) -> tuple:
    """
    Validate order before placing.
    
    Checks:
    - Can get asset info
    - Can get current price
    - Order meets minimum size requirement
    
    Returns:
        (success: bool, result: str|dict)
    """
    asset_info = get_asset_info(pair)
    if not asset_info:
        return False, "Could not get asset info"
    
    current_price = get_ticker_price(pair)
    if not current_price:
        return False, "Could not get price"
    
    volume_needed = target_usd / current_price
    min_volume = asset_info['ordermin'] * CONFIG['MIN_ORDER_MARGIN']
    
    if volume_needed < min_volume:
        return False, f"Order too small: {volume_needed:.6f} < {min_volume:.6f}"
    
    return True, {
        'volume': volume_needed, 
        'price': current_price,
        'lot_decimals': asset_info.get('lot_decimals', 8)
    }


def check_order_filled(txid: str) -> Optional[dict]:
    """
    Check if an order has been filled.
    
    This fixes the major bug in original code where positions were
    added immediately after placing orders without confirming fills.
    
    Returns:
        - {'filled': True, 'volume': x, 'avg_price': y, 'cost': z} if filled
        - {'filled': False, 'status': 'open'|'canceled'|'expired'} otherwise
        - None on error
    """
    response = query_orders([txid])
    
    if response.get('error'):
        return None
    
    orders = response.get('result', {})
    order = orders.get(txid)
    
    if not order:
        return None
    
    status = order.get('status')
    
    if status == 'closed':
        # Order fully filled
        return {
            'filled': True,
            'volume': float(order.get('vol_exec', 0)),
            'avg_price': float(order.get('price', 0)),
            'cost': float(order.get('cost', 0))
        }
    elif status in ['canceled', 'expired']:
        return {'filled': False, 'status': status}
    else:
        # Still open or pending
        return {'filled': False, 'status': 'open'}


def process_pending_orders():
    """
    Check and process all pending orders.
    
    - Confirms fills and adds to positions
    - Cancels timed-out orders
    - Removes canceled/expired orders from pending
    """
    pending = state.get_pending_orders()
    
    for order in pending:
        txid = order.get('txid')
        if not txid:
            continue
        
        # Check timeout
        try:
            order_time = datetime.fromisoformat(order['time'])
            timeout = timedelta(seconds=CONFIG['ORDER_TIMEOUT_SECONDS'])
            
            if datetime.now() - order_time > timeout:
                logger.info(f"Order {txid} timed out, cancelling...")
                cancel_order(txid)
                state.remove_pending_order(txid)
                continue
        except (KeyError, ValueError):
            pass
        
        # Check fill status
        fill_info = check_order_filled(txid)
        
        if fill_info is None:
            continue
        
        if fill_info.get('filled'):
            logger.info(f"Order {txid} FILLED at ${fill_info['avg_price']:.4f}")
            
            # Add position with ACTUAL fill price (not signal price)
            position = {
                'pair': order['pair'],
                'action': order['action'],
                'strategy': order.get('strategy', 'MEAN_REVERSION'),
                'entry_price': fill_info['avg_price'],
                'volume': fill_info['volume'],
                'bb_middle': order['bb_middle'],
                'atr': order['atr'],
                'take_profit': order.get('take_profit'),
                'stop_loss': order.get('stop_loss'),
                'entry_time': datetime.now().isoformat(),
            }
            state.add_position(position)
            state.remove_pending_order(txid)
            
            # Send notification
            notify_position_opened(
                order['pair'], 
                order['action'], 
                fill_info['avg_price'], 
                fill_info['cost']
            )
        
        elif fill_info.get('status') in ['canceled', 'expired']:
            logger.info(f"Order {txid} was {fill_info['status']}")
            state.remove_pending_order(txid)


def open_position(pair: str, signal: dict) -> bool:
    """
    Place order to open a new position.
    
    Uses market orders for immediate fill (more reliable).
    Tracks order as 'pending' until fill is confirmed.
    """
    try:
        # Refresh balance before sizing
        current_balance = get_account_balance()
        state.set('balance', current_balance)
        
        target_usd = current_balance * CONFIG['POSITION_SIZE_PERCENT'] / 100
        
        passed, result = preflight_check(pair, target_usd)
        if not passed:
            logger.warning(f"Pre-flight failed for {pair}: {result}")
            return False
        
        volume = result['volume']
        order_type = 'buy' if signal['action'] == 'LONG' else 'sell'
        
        # Use market order for immediate fill
        order = place_market_order(pair, order_type, volume)
        
        if order:
            txid = order.get('txid', [''])[0]
            
            # Track as PENDING until fill confirmed
            state.add_pending_order({
                'txid': txid,
                'pair': pair,
                'action': signal['action'],
                'strategy': signal.get('strategy', 'MEAN_REVERSION'),
                'volume': volume,
                'bb_middle': signal['bb_middle'],
                'atr': signal['atr'],
                'take_profit': signal.get('take_profit'),
                'stop_loss': signal.get('stop_loss'),
                'time': datetime.now().isoformat()
            })
            return True
        
    except Exception as e:
        logger.error(f"Error opening position: {e}", exc_info=True)
    
    return False


# =============================================================================
# Position Management
# =============================================================================

def calculate_candles_held(entry_time_str: str) -> int:
    """
    Calculate actual candles held based on elapsed time.
    
    Fixes original bug where candles_held was incremented every
    loop iteration (~75 seconds) instead of per actual candle (15 min).
    """
    try:
        entry_time = datetime.fromisoformat(entry_time_str)
        elapsed = datetime.now() - entry_time
        candles = int(elapsed.total_seconds() / (CONFIG['TIMEFRAME'] * 60))
        return candles
    except (ValueError, TypeError):
        return 0


def check_and_close_positions():
    """
    Check all positions for exit conditions.
    
    Exit conditions vary by strategy:
    
    MEAN REVERSION:
    - Take Profit: Price returned to middle Bollinger Band
    - Stop Loss: ATR-based (1.5x ATR)
    - Time Stop: MAX_HOLD_CANDLES
    
    TREND FOLLOWING:
    - Take Profit: 2x ATR from entry
    - Stop Loss: 1x ATR from entry
    - Time Stop: MAX_HOLD_CANDLES
    """
    positions = state.get_positions()
    
    for pos in positions:
        pair = pos['pair']
        current_price = get_ticker_price(pair)
        
        if not current_price:
            continue
        
        # Calculate actual candles held
        candles_held = calculate_candles_held(pos['entry_time'])
        
        # Calculate P&L
        if pos['action'] == 'LONG':
            pnl_percent = ((current_price - pos['entry_price']) / pos['entry_price']) * 100 * CONFIG['LEVERAGE']
        else:
            pnl_percent = ((pos['entry_price'] - current_price) / pos['entry_price']) * 100 * CONFIG['LEVERAGE']
        
        pnl_usd = (pos['volume'] * pos['entry_price']) * (pnl_percent / 100)
        
        should_close = False
        reason = ""
        
        strategy = pos.get('strategy', 'MEAN_REVERSION')
        
        if strategy == 'MEAN_REVERSION':
            # =================================================================
            # MEAN REVERSION EXIT LOGIC
            # =================================================================
            
            # Take profit: Return to middle BB
            if pos['action'] == 'LONG' and current_price >= pos['bb_middle']:
                should_close = True
                reason = "Take Profit (Middle BB)"
            elif pos['action'] == 'SHORT' and current_price <= pos['bb_middle']:
                should_close = True
                reason = "Take Profit (Middle BB)"
            
            # Stop loss: ATR-based
            stop_distance = pos['atr'] * CONFIG['ATR_STOP_MULTIPLIER']
            if pos['action'] == 'LONG' and current_price <= (pos['entry_price'] - stop_distance):
                should_close = True
                reason = f"Stop Loss (ATR: -{stop_distance:.4f})"
            elif pos['action'] == 'SHORT' and current_price >= (pos['entry_price'] + stop_distance):
                should_close = True
                reason = f"Stop Loss (ATR: +{stop_distance:.4f})"
        
        else:
            # =================================================================
            # TREND FOLLOWING EXIT LOGIC
            # =================================================================
            
            take_profit = pos.get('take_profit')
            stop_loss = pos.get('stop_loss')
            
            if take_profit and stop_loss:
                # Use stored TP/SL levels
                if pos['action'] == 'LONG':
                    if current_price >= take_profit:
                        should_close = True
                        reason = "Take Profit (2x ATR)"
                    elif current_price <= stop_loss:
                        should_close = True
                        reason = "Stop Loss (1x ATR)"
                else:  # SHORT
                    if current_price <= take_profit:
                        should_close = True
                        reason = "Take Profit (2x ATR)"
                    elif current_price >= stop_loss:
                        should_close = True
                        reason = "Stop Loss (1x ATR)"
            else:
                # Fallback to ATR-based exits
                atr = pos['atr']
                if pos['action'] == 'LONG':
                    if current_price >= pos['entry_price'] + (atr * 2):
                        should_close = True
                        reason = "Take Profit (2x ATR)"
                    elif current_price <= pos['entry_price'] - atr:
                        should_close = True
                        reason = "Stop Loss (1x ATR)"
                else:
                    if current_price <= pos['entry_price'] - (atr * 2):
                        should_close = True
                        reason = "Take Profit (2x ATR)"
                    elif current_price >= pos['entry_price'] + atr:
                        should_close = True
                        reason = "Stop Loss (1x ATR)"
        
        # Time stop (applies to both strategies)
        if candles_held >= CONFIG['MAX_HOLD_CANDLES']:
            should_close = True
            hold_minutes = candles_held * CONFIG['TIMEFRAME']
            reason = f"Time Stop ({candles_held} candles / {hold_minutes} min)"
        
        if should_close:
            close_position(pos, current_price, pnl_usd, pnl_percent, reason)


def close_position(pos: dict, exit_price: float, pnl_usd: float, 
                   pnl_percent: float, reason: str):
    """Close a position with market order."""
    try:
        pair = pos['pair']
        order_type = 'sell' if pos['action'] == 'LONG' else 'buy'
        
        # Always use market for exits (fill reliability > slippage)
        order = place_market_order(pair, order_type, pos['volume'])
        
        if order:
            logger.info(f"Closed {pos['action']} {pair}: {reason} - P&L: ${pnl_usd:.2f} ({pnl_percent:.2f}%)")
            
            # Record trade
            state.add_trade({
                'pair': pair,
                'action': pos['action'],
                'entry': pos['entry_price'],
                'exit': exit_price,
                'pnl': round(pnl_usd, 2),
                'pnl_percent': round(pnl_percent, 2),
                'reason': reason,
                'time': datetime.now().isoformat()
            })
            
            state.update_pnl(pnl_usd)
            state.remove_position(pos)
            
            # Notify
            notify_position_closed(
                pair, pos['action'], pos['entry_price'], 
                exit_price, pnl_usd, reason
            )
        
    except Exception as e:
        logger.error(f"Error closing position: {e}", exc_info=True)


def sync_with_kraken():
    """
    Sync local state with actual Kraken positions.
    
    Call periodically to detect any discrepancies between
    what we think we have and what's actually on the exchange.
    """
    try:
        response = get_open_positions()
        if response.get('error'):
            return
        
        kraken_positions = response.get('result', {})
        local_positions = state.get_positions()
        
        if len(kraken_positions) != len(local_positions):
            logger.warning(
                f"Position sync mismatch: Kraken={len(kraken_positions)}, "
                f"Local={len(local_positions)}"
            )
            # Could implement auto-reconciliation here
        
    except Exception as e:
        logger.error(f"Error syncing positions: {e}")
