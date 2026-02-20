# notifications.py - Async email notifications
import smtplib
import queue
import threading
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

from config import CONFIG

logger = logging.getLogger(__name__)

# Email queue for async sending (non-blocking)
email_queue = queue.Queue()


def email_worker():
    """
    Background worker for sending emails.
    
    Runs in a daemon thread, picks up emails from queue,
    sends them, and continues. Dies with main process.
    """
    while True:
        try:
            subject, body = email_queue.get(timeout=60)
            _send_email_sync(subject, body)
            email_queue.task_done()
        except queue.Empty:
            continue
        except Exception as e:
            logger.error(f"Email worker error: {e}")


def _send_email_sync(subject: str, body: str):
    """
    Synchronous email sending (called by worker thread).
    
    Uses Gmail SMTP with TLS.
    """
    if not all([CONFIG['EMAIL_FROM'], CONFIG['EMAIL_PASSWORD'], CONFIG['EMAIL_TO']]):
        logger.debug("Email not configured, skipping notification")
        return
    
    try:
        msg = MIMEMultipart()
        msg['From'] = CONFIG['EMAIL_FROM']
        msg['To'] = CONFIG['EMAIL_TO']
        msg['Subject'] = subject
        msg.attach(MIMEText(body, 'plain'))
        
        server = smtplib.SMTP('smtp.gmail.com', 587, timeout=30)
        server.starttls()
        server.login(CONFIG['EMAIL_FROM'], CONFIG['EMAIL_PASSWORD'])
        server.send_message(msg)
        server.quit()
        
        logger.info(f"Email sent: {subject}")
        
    except smtplib.SMTPAuthenticationError:
        logger.error("Email authentication failed - check EMAIL_PASSWORD (use app password)")
    except smtplib.SMTPException as e:
        logger.error(f"SMTP error: {e}")
    except Exception as e:
        logger.error(f"Email error: {e}")


def send_email(subject: str, body: str):
    """
    Queue email for async sending.
    
    Non-blocking - returns immediately.
    Email is sent by background worker thread.
    """
    email_queue.put((subject, body))


def start_email_worker():
    """Start the background email worker thread"""
    thread = threading.Thread(target=email_worker, daemon=True, name="EmailWorker")
    thread.start()
    logger.debug("Email worker started")


# =============================================================================
# Notification Functions
# =============================================================================

def notify_position_opened(pair: str, action: str, price: float, size: float):
    """Send notification for opened position"""
    emoji = '🟢' if action == 'LONG' else '🔴'
    subject = f"{emoji} {action} Opened - {pair}"
    
    body = f"""
Kraken Spot Margin Bot - Position Opened

Pair: {pair}
Direction: {action}
Entry Price: ${price:.4f}
Position Size: ${size:.2f}
Leverage: {CONFIG['LEVERAGE']}x

Strategy: Bollinger Band + RSI + ADX Mean Reversion

Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

---
This is an automated notification.
"""
    send_email(subject, body)


def notify_position_closed(pair: str, action: str, entry: float, 
                          exit_price: float, pnl: float, reason: str):
    """Send notification for closed position"""
    emoji = '✅' if pnl > 0 else '❌'
    pnl_emoji = '📈' if pnl > 0 else '📉'
    
    pnl_percent = ((exit_price - entry) / entry * 100 * CONFIG['LEVERAGE'])
    if action == 'SHORT':
        pnl_percent = -pnl_percent
    
    subject = f"{emoji} {action} Closed - {pair} | ${pnl:+.2f}"
    
    body = f"""
Kraken Spot Margin Bot - Position Closed

Pair: {pair}
Direction: {action}
Entry Price: ${entry:.4f}
Exit Price: ${exit_price:.4f}

{pnl_emoji} P&L: ${pnl:.2f} ({pnl_percent:+.2f}%)

Exit Reason: {reason}

Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

---
This is an automated notification.
"""
    send_email(subject, body)


def notify_bot_stopped(reason: str, balance: float, total_pnl: float):
    """Send notification when bot stops"""
    subject = f"🛑 Bot Stopped - {reason}"
    
    body = f"""
Kraken Spot Margin Bot - STOPPED

Reason: {reason}

Final Balance: ${balance:.2f}
Total P&L: ${total_pnl:.2f}

Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

The bot has stopped and will not open new positions.
Please check the dashboard or logs for details.

---
This is an automated notification.
"""
    send_email(subject, body)


def notify_error(error_type: str, details: str):
    """Send notification for critical errors"""
    subject = f"⚠️ Bot Error - {error_type}"
    
    body = f"""
Kraken Spot Margin Bot - Error Alert

Error Type: {error_type}

Details:
{details}

Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

Please check the bot immediately.

---
This is an automated notification.
"""
    send_email(subject, body)
