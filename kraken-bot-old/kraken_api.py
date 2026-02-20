# kraken_api.py - Kraken API wrapper with rate limiting
import time
import hmac
import hashlib
import base64
import urllib.parse
import requests
import threading
import logging
from typing import Optional, Dict, List, Any

from config import CONFIG

logger = logging.getLogger(__name__)


class RateLimiter:
    """
    Simple rate limiter for API calls.
    
    Kraken rate limits:
    - Public endpoints: ~1 call/second
    - Private endpoints: Starts at 15, decays by 1 every 3 seconds
    
    We use a conservative 1 second minimum between all calls.
    """
    
    def __init__(self, min_interval: float):
        self._min_interval = min_interval
        self._last_call = 0.0
        self._lock = threading.Lock()
    
    def wait(self):
        """Block until rate limit allows another call"""
        with self._lock:
            now = time.time()
            elapsed = now - self._last_call
            if elapsed < self._min_interval:
                sleep_time = self._min_interval - elapsed
                time.sleep(sleep_time)
            self._last_call = time.time()


# Global rate limiter
rate_limiter = RateLimiter(CONFIG['API_CALL_INTERVAL'])


def get_kraken_signature(urlpath: str, data: dict, secret: str) -> str:
    """Generate Kraken API signature"""
    postdata = urllib.parse.urlencode(data)
    encoded = (str(data['nonce']) + postdata).encode()
    message = urlpath.encode() + hashlib.sha256(encoded).digest()
    mac = hmac.new(base64.b64decode(secret), message, hashlib.sha512)
    return base64.b64encode(mac.digest()).decode()


def kraken_request(uri_path: str, data: dict) -> dict:
    """
    Make authenticated Kraken API request.
    
    Args:
        uri_path: API endpoint path (e.g., '/0/private/Balance')
        data: Request data (must include 'nonce')
    
    Returns:
        Response JSON as dict
    """
    rate_limiter.wait()
    
    if not CONFIG['API_KEY'] or not CONFIG['API_SECRET']:
        logger.error("API credentials not configured")
        return {'error': ['API credentials not configured']}
    
    headers = {
        'API-Key': CONFIG['API_KEY'],
        'API-Sign': get_kraken_signature(uri_path, data, CONFIG['API_SECRET'])
    }
    url = CONFIG['BASE_URL'] + uri_path
    
    try:
        response = requests.post(url, headers=headers, data=data, timeout=30)
        response.raise_for_status()
        result = response.json()
        
        if result.get('error'):
            logger.error(f"Kraken API error ({uri_path}): {result['error']}")
        
        return result
    
    except requests.exceptions.Timeout:
        logger.error(f"Kraken request timeout ({uri_path})")
        return {'error': ['Request timeout']}
    except requests.exceptions.RequestException as e:
        logger.error(f"Kraken request failed ({uri_path}): {e}")
        return {'error': [str(e)]}
    except ValueError as e:
        logger.error(f"Invalid JSON response ({uri_path}): {e}")
        return {'error': ['Invalid JSON response']}


def kraken_public_request(endpoint: str, params: dict = None) -> dict:
    """
    Make public (unauthenticated) Kraken API request.
    
    Args:
        endpoint: API endpoint (e.g., '/0/public/OHLC')
        params: Query parameters
    
    Returns:
        Response JSON as dict
    """
    rate_limiter.wait()
    
    url = f"{CONFIG['BASE_URL']}{endpoint}"
    
    try:
        response = requests.get(url, params=params, timeout=30)
        response.raise_for_status()
        return response.json()
    
    except requests.exceptions.Timeout:
        logger.error(f"Kraken public request timeout ({endpoint})")
        return {'error': ['Request timeout']}
    except requests.exceptions.RequestException as e:
        logger.error(f"Kraken public request failed ({endpoint}): {e}")
        return {'error': [str(e)]}
    except ValueError as e:
        logger.error(f"Invalid JSON response ({endpoint}): {e}")
        return {'error': ['Invalid JSON response']}


# =============================================================================
# Account Functions
# =============================================================================

def get_account_balance() -> float:
    """Get USD balance from Kraken"""
    data = {'nonce': str(int(time.time() * 1000))}
    response = kraken_request('/0/private/Balance', data)
    
    if response.get('error'):
        return 0.0
    
    result = response.get('result', {})
    # Kraken uses ZUSD for USD balance
    return float(result.get('ZUSD', 0))


def get_trade_balance() -> dict:
    """Get trade balance including margin info"""
    data = {'nonce': str(int(time.time() * 1000))}
    response = kraken_request('/0/private/TradeBalance', data)
    
    if response.get('error'):
        return {}
    
    return response.get('result', {})


def get_open_positions() -> dict:
    """
    Get actual open positions from Kraken.
    
    Use this to sync local state with actual exchange state.
    """
    data = {
        'nonce': str(int(time.time() * 1000)),
        'docalcs': 'true'  # Include P&L calculations
    }
    return kraken_request('/0/private/OpenPositions', data)


# =============================================================================
# Market Data Functions
# =============================================================================

def get_ohlc_data(pair: str, interval: int = 15) -> Optional[list]:
    """
    Get OHLC candle data.
    
    Args:
        pair: Trading pair (e.g., 'ETHUSD')
        interval: Candle interval in minutes
    
    Returns:
        List of candles: [time, open, high, low, close, vwap, volume, count]
    """
    params = {'pair': pair, 'interval': interval}
    data = kraken_public_request('/0/public/OHLC', params)
    
    if data.get('error'):
        return None
    
    result = data.get('result', {})
    for key in result:
        if key != 'last':
            return result[key]
    return None


def get_ticker_price(pair: str) -> Optional[float]:
    """Get current last traded price"""
    params = {'pair': pair}
    data = kraken_public_request('/0/public/Ticker', params)
    
    if data.get('error'):
        return None
    
    result = data.get('result', {})
    for key in result:
        # 'c' = last trade closed [price, lot volume]
        return float(result[key]['c'][0])
    return None


def get_asset_info(pair: str) -> Optional[dict]:
    """Get asset pair info including minimum order size"""
    params = {'pair': pair}
    data = kraken_public_request('/0/public/AssetPairs', params)
    
    if data.get('error'):
        return None
    
    result = data.get('result', {})
    for key in result:
        return {
            'ordermin': float(result[key].get('ordermin', 0)),
            'pair_decimals': result[key].get('pair_decimals', 8),
            'lot_decimals': result[key].get('lot_decimals', 8),
        }
    return None


# =============================================================================
# Order Functions
# =============================================================================

def get_open_orders() -> dict:
    """Get all open orders"""
    data = {'nonce': str(int(time.time() * 1000))}
    return kraken_request('/0/private/OpenOrders', data)


def query_orders(txids: list) -> dict:
    """
    Query specific orders by transaction ID.
    
    Use this to check if an order has been filled.
    """
    data = {
        'nonce': str(int(time.time() * 1000)),
        'txid': ','.join(txids),
        'trades': 'true'  # Include trade info
    }
    return kraken_request('/0/private/QueryOrders', data)


def cancel_order(txid: str) -> dict:
    """Cancel an order by transaction ID"""
    data = {
        'nonce': str(int(time.time() * 1000)),
        'txid': txid
    }
    response = kraken_request('/0/private/CancelOrder', data)
    
    if not response.get('error'):
        logger.info(f"Order cancelled: {txid}")
    
    return response


def place_limit_order(pair: str, order_type: str, volume: float, price: float) -> Optional[dict]:
    """
    Place a limit order.
    
    Args:
        pair: Trading pair
        order_type: 'buy' or 'sell'
        volume: Order size in base currency
        price: Limit price
    
    Returns:
        Order result dict or None on error
    
    Note: Removed 'oflags': 'post' to allow immediate fills.
    Post-only orders are rejected if they would immediately match,
    which can cause entry failures in fast markets.
    """
    asset_info = get_asset_info(pair)
    lot_decimals = asset_info.get('lot_decimals', 8) if asset_info else 8
    pair_decimals = asset_info.get('pair_decimals', 8) if asset_info else 8
    
    data = {
        'nonce': str(int(time.time() * 1000)),
        'ordertype': 'limit',
        'type': order_type,
        'volume': f"{volume:.{lot_decimals}f}",
        'pair': pair,
        'price': f"{price:.{pair_decimals}f}",
        'leverage': str(CONFIG['LEVERAGE']),
    }
    
    response = kraken_request('/0/private/AddOrder', data)
    
    if response.get('error'):
        logger.error(f"Limit order error: {response['error']}")
        return None
    
    result = response.get('result')
    if result:
        txid = result.get('txid', [''])[0]
        logger.info(f"Limit order placed: {order_type} {volume:.6f} {pair} @ {price:.4f}, txid={txid}")
    
    return result


def place_market_order(pair: str, order_type: str, volume: float) -> Optional[dict]:
    """
    Place a market order.
    
    Market orders fill immediately at best available price.
    Use for exits where fill reliability is more important than price.
    """
    asset_info = get_asset_info(pair)
    lot_decimals = asset_info.get('lot_decimals', 8) if asset_info else 8
    
    data = {
        'nonce': str(int(time.time() * 1000)),
        'ordertype': 'market',
        'type': order_type,
        'volume': f"{volume:.{lot_decimals}f}",
        'pair': pair,
        'leverage': str(CONFIG['LEVERAGE'])
    }
    
    response = kraken_request('/0/private/AddOrder', data)
    
    if response.get('error'):
        logger.error(f"Market order error: {response['error']}")
        return None
    
    result = response.get('result')
    if result:
        txid = result.get('txid', [''])[0]
        logger.info(f"Market order placed: {order_type} {volume:.6f} {pair}, txid={txid}")
    
    return result
