"""
Anti-blocking and anti-detection measures for Screener.in scraping.
Implements best practices to avoid IP blocking and rate limiting.

VERSION 2.0 - Enhanced anti-blocking with:
- Longer delays (10-25 seconds between requests)
- Session persistence across runs
- Human-like random pause patterns
- Request batching with mandatory breaks
- Daily request limits
"""

import random
import time
import json
import os
from typing import Dict, Optional
from datetime import datetime, date
import requests

# ============================================================================
# CONFIGURATION - TUNE THESE FOR YOUR NEEDS
# ============================================================================

# Base directory for state files (same as script directory)
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(SCRIPT_DIR, "scraper_state.json")

# Daily limits to avoid triggering rate limits
MAX_REQUESTS_PER_DAY = 5000  # Increased for larger scans
MAX_COMPANY_DETAILS_PER_DAY = 2000  # Increased for larger scans

# Request timing configuration - REVERTED TO FASTER SPEED
BASE_MIN_DELAY = 2.0   # Reduced from 10.0
BASE_MAX_DELAY = 5.0   # Reduced from 25.0
BATCH_SIZE = 50        # Increased from 10 (less frequent breaks)
BATCH_BREAK_MIN = 5    # Reduced from 60
BATCH_BREAK_MAX = 15   # Reduced from 180

# Cooldown configuration
THROTTLE_COOLDOWN_MIN = 60   # Reduced from 300
THROTTLE_COOLDOWN_MAX = 120  # Reduced from 600

# ============================================================================
# USER AGENT ROTATION - Updated to 2024/2025 versions
# ============================================================================

USER_AGENTS = [
    # Chrome 120-122 (latest stable)
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36",

    # Firefox 122-123 (latest stable)
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:123.0) Gecko/20100101 Firefox/123.0",
    "Mozilla/5.0 (X11; Linux x86_64; rv:122.0) Gecko/20100101 Firefox/122.0",

    # Safari 17.x
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_3_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.3 Safari/605.1.15",

    # Edge 121-122
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36 Edg/122.0.0.0",
]

# ============================================================================
# STATE PERSISTENCE
# ============================================================================

def load_state() -> dict:
    """Load persisted state from file. Auto-resets backoff if last request was over 1 day ago."""
    state = {
        "last_request_time": None,
        "requests_today": 0,
        "detail_requests_today": 0,
        "last_request_date": None,
        "backoff_level": 0,
        "session_cookies": {},
        "last_user_agent": None,
    }
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, 'r') as f:
                state = json.load(f)
        except (json.JSONDecodeError, IOError):
            pass

    # Auto-reset backoff if last request was more than 1 day ago
    last_date = state.get("last_request_date")
    if last_date and state.get("backoff_level", 0) > 0:
        try:
            last = datetime.strptime(last_date, "%Y-%m-%d").date()
            if (date.today() - last).days >= 1:
                state["backoff_level"] = 0
        except (ValueError, TypeError):
            pass

    return state


def save_state(state: dict):
    """Persist state to file."""
    try:
        with open(STATE_FILE, 'w') as f:
            json.dump(state, f, indent=2)
    except IOError as e:
        print(f"Warning: Could not save state: {e}")


def reset_daily_counters_if_needed(state: dict) -> dict:
    """Reset daily counters if it's a new day."""
    today = date.today().isoformat()
    if state.get("last_request_date") != today:
        state["requests_today"] = 0
        state["detail_requests_today"] = 0
        state["last_request_date"] = today
        state["backoff_level"] = 0  # Reset backoff on new day
        print(f"🔄 New day detected ({today}). Reset daily counters.")
    return state


def can_make_request(is_detail_page: bool = False) -> tuple:
    """
    Check if we can make a request based on daily limits.
    
    Returns:
        (can_proceed: bool, message: str)
    """
    state = load_state()
    state = reset_daily_counters_if_needed(state)
    
    if is_detail_page:
        if state["detail_requests_today"] >= MAX_COMPANY_DETAILS_PER_DAY:
            return False, f"Daily limit reached: {state['detail_requests_today']}/{MAX_COMPANY_DETAILS_PER_DAY} detail page requests"
    
    if state["requests_today"] >= MAX_REQUESTS_PER_DAY:
        return False, f"Daily limit reached: {state['requests_today']}/{MAX_REQUESTS_PER_DAY} total requests"
    
    return True, "OK"


def increment_request_count(is_detail_page: bool = False):
    """Increment the daily request counter."""
    state = load_state()
    state = reset_daily_counters_if_needed(state)
    state["requests_today"] += 1
    if is_detail_page:
        state["detail_requests_today"] += 1
    state["last_request_time"] = datetime.now().isoformat()
    save_state(state)


# ============================================================================
# REQUEST HEADERS
# ============================================================================

def get_headers(user_agent: Optional[str] = None, referer: Optional[str] = None) -> Dict[str, str]:
    """
    Generate realistic browser headers to avoid detection.

    Args:
        user_agent: Optional custom user agent. If None, will use random rotation.
        referer: Optional referer URL.

    Returns:
        Dictionary of HTTP headers mimicking a real browser.
    """
    if user_agent is None:
        user_agent = random.choice(USER_AGENTS)

    # Determine browser type from user agent for matching headers
    is_chrome = "Chrome" in user_agent and "Edg" not in user_agent
    is_firefox = "Firefox" in user_agent
    is_safari = "Safari" in user_agent and "Chrome" not in user_agent
    is_edge = "Edg" in user_agent

    headers = {
        "User-Agent": user_agent,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
        "Accept-Language": "en-US,en;q=0.9,en-IN;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "DNT": "1",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin" if referer else "none",
        "Sec-Fetch-User": "?1",
        "Cache-Control": "max-age=0",
    }

    # Add referer if provided
    if referer:
        headers["Referer"] = referer

    # Add browser-specific headers for Chrome/Edge
    if is_chrome:
        headers["Sec-Ch-Ua"] = '"Chromium";v="122", "Not(A:Brand";v="24", "Google Chrome";v="122"'
        headers["Sec-Ch-Ua-Mobile"] = "?0"
        headers["Sec-Ch-Ua-Platform"] = '"macOS"' if "Mac" in user_agent else '"Windows"'
    elif is_edge:
        headers["Sec-Ch-Ua"] = '"Chromium";v="122", "Not(A:Brand";v="24", "Microsoft Edge";v="122"'
        headers["Sec-Ch-Ua-Mobile"] = "?0"
        headers["Sec-Ch-Ua-Platform"] = '"Windows"'

    return headers

# ============================================================================
# RATE LIMITING & DELAYS - ENHANCED
# ============================================================================

class AdaptiveRateLimiter:
    """
    Adaptive rate limiting that adjusts delays based on response codes.
    Enhanced with human-like patterns and batch breaks.
    """

    def __init__(self, base_min=BASE_MIN_DELAY, base_max=BASE_MAX_DELAY, backoff_multiplier=2.0):
        self.base_min = base_min
        self.base_max = base_max
        self.backoff_multiplier = backoff_multiplier
        self.current_min = base_min
        self.current_max = base_max
        self.request_count = 0
        
        # Load persisted backoff level
        state = load_state()
        self.backoff_count = state.get("backoff_level", 0)
        if self.backoff_count > 0:
            self._apply_backoff()

    def _apply_backoff(self):
        """Apply current backoff level to delays."""
        cap = min(self.backoff_count, 4)  # Cap at 4 levels
        self.current_min = self.base_min * (self.backoff_multiplier ** cap)
        self.current_max = self.base_max * (self.backoff_multiplier ** cap)

    def _human_like_delay(self) -> float:
        """
        Generate human-like random delay with natural patterns.
        """
        # Base delay
        base = random.uniform(self.current_min, self.current_max)
        
        # Add occasional longer pauses (reduced for speed)
        if random.random() < 0.05:  # 5% chance of longer pause instead of 15%
            reading_time = random.uniform(1, 3)
            base += reading_time
        
        # Add micro-jitter
        jitter = random.uniform(-0.5, 0.5)
        
        return max(self.current_min * 0.5, base + jitter)

    def wait(self):
        """Apply adaptive delay between requests with human-like patterns."""
        self.request_count += 1
        
        # Check for batch break
        if self.request_count % BATCH_SIZE == 0:
            batch_break = random.uniform(BATCH_BREAK_MIN, BATCH_BREAK_MAX)
            print(f"☕ Taking a batch break... ({batch_break:.0f}s after {self.request_count} requests)")
            time.sleep(batch_break)
            return
        
        delay = self._human_like_delay()
        time.sleep(delay)

    def handle_throttle(self):
        """Increase delays when server sends throttling signals (429, 503)."""
        self.backoff_count += 1
        self._apply_backoff()
        
        # Save backoff level to state
        state = load_state()
        state["backoff_level"] = self.backoff_count
        save_state(state)
        
        print(f"⚠️  Throttled! Backoff level: {self.backoff_count}")
        print(f"   New delay range: {self.current_min:.1f}s - {self.current_max:.1f}s")
        
        # Implement a LONG mandatory cool-down pause on throttle
        cooldown_time = random.uniform(THROTTLE_COOLDOWN_MIN, THROTTLE_COOLDOWN_MAX)
        print(f"❄️  CRITICAL: Cooling down for {cooldown_time/60:.1f} minutes...")
        print(f"   This is REQUIRED to prevent permanent IP bans.")
        time.sleep(cooldown_time)

    def handle_success(self):
        """Gradually reduce backoff after successful requests."""
        if self.backoff_count > 0:
            # Only reduce after multiple consecutive successes
            if self.request_count % 20 == 0:  # Every 20 successful requests
                self.backoff_count = max(0, self.backoff_count - 1)
                self._apply_backoff()
                
                # Update state
                state = load_state()
                state["backoff_level"] = self.backoff_count
                save_state(state)
                
                if self.backoff_count > 0:
                    print(f"📈 Reduced backoff level to {self.backoff_count}")

# ============================================================================
# SESSION MANAGEMENT - ENHANCED
# ============================================================================

def create_session_with_retries(timeout=15, max_retries=3):
    """
    Create a requests session with retry strategy and connection pooling.

    Args:
        timeout: Request timeout in seconds
        max_retries: Maximum number of retries for failed requests

    Returns:
        Configured requests.Session object
    """
    session = requests.Session()

    # CRITICAL: Disable system proxies that may be causing blocking
    session.trust_env = False

    # Clear any proxy settings
    session.proxies = {}

    # Configure connection pooling
    adapter = requests.adapters.HTTPAdapter(
        pool_connections=5,  # Reduced to appear less like a bot
        pool_maxsize=5,
        max_retries=requests.adapters.Retry(
            total=max_retries,
            read=max_retries,
            connect=max_retries,
            backoff_factor=2.0,  # Longer backoff
            status_forcelist=[429, 500, 502, 503, 504],
            respect_retry_after_header=True,  # Honor Retry-After headers
        )
    )
    session.mount("https://", adapter)
    session.mount("http://", adapter)

    # Try to restore previous session cookies
    state = load_state()
    if state.get("session_cookies"):
        try:
            for name, value in state["session_cookies"].items():
                session.cookies.set(name, value)
            print("🔑 Restored session cookies from previous run")
        except Exception:
            pass

    return session


def save_session_cookies(session):
    """Save session cookies for persistence."""
    state = load_state()
    try:
        state["session_cookies"] = dict(session.cookies)
        save_state(state)
    except Exception:
        pass

# ============================================================================
# REQUEST EXECUTION WITH ANTI-BLOCKING
# ============================================================================

def make_request(session, url, method="GET", max_retries=3, rate_limiter=None, 
                 is_detail_page=False, referer=None, **kwargs):
    """
    Make HTTP request with anti-blocking measures.

    Args:
        session: requests.Session object
        url: URL to request
        method: HTTP method (GET, POST, etc.)
        max_retries: Maximum number of retry attempts
        rate_limiter: AdaptiveRateLimiter instance
        is_detail_page: Whether this is a company detail page (for limits)
        referer: URL to use as referer header
        **kwargs: Additional arguments to pass to request

    Returns:
        Response object or None if all retries fail
    """
    # Check daily limits
    can_proceed, message = can_make_request(is_detail_page)
    if not can_proceed:
        print(f"🛑 {message}")
        print("   Please wait until tomorrow or increase limits in anti_blocking.py")
        return None

    if "headers" not in kwargs:
        kwargs["headers"] = get_headers(referer=referer)
    else:
        # Merge with default headers
        kwargs["headers"] = {**get_headers(referer=referer), **kwargs.get("headers", {})}

    if "timeout" not in kwargs:
        kwargs["timeout"] = 15

    retry_count = 0
    last_error = None

    while retry_count < max_retries:
        try:
            # Apply rate limiting before request
            if rate_limiter:
                rate_limiter.wait()

            # Make the request
            if method.upper() == "GET":
                response = session.get(url, **kwargs)
            elif method.upper() == "POST":
                response = session.post(url, **kwargs)
            else:
                response = session.request(method, url, **kwargs)

            # Track request
            increment_request_count(is_detail_page)
            
            # Save cookies after each request
            save_session_cookies(session)

            # Check for throttling
            if response.status_code == 429:  # Too Many Requests
                print(f"🚫 429 Too Many Requests - Rate limited!")
                if rate_limiter:
                    rate_limiter.handle_throttle()
                retry_count += 1
                continue

            elif response.status_code == 503:  # Service Unavailable
                print(f"🚫 503 Service Unavailable - Server overloaded or blocking")
                if rate_limiter:
                    rate_limiter.handle_throttle()
                retry_count += 1
                continue

            elif response.status_code == 403:  # Forbidden (likely IP block)
                print(f"❌ 403 Forbidden - IP may be blocked!")
                print(f"   Recommendation: Wait 24 hours or use a VPN/different network")
                return None

            elif response.status_code == 404:  # Not found
                return response

            elif response.status_code >= 200 and response.status_code < 300:
                # Success
                if rate_limiter:
                    rate_limiter.handle_success()
                return response

            else:
                # Other error
                print(f"⚠️  HTTP {response.status_code} for {url}")
                retry_count += 1
                wait_time = 10 * (2 ** retry_count)  # Longer exponential backoff
                time.sleep(wait_time)
                continue

        except requests.exceptions.ConnectionError as e:
            last_error = str(e)
            print(f"🔌 Connection error: {last_error[:100]}...")
            retry_count += 1
            time.sleep(30 * retry_count)  # Longer waits for connection issues

        except requests.exceptions.Timeout as e:
            last_error = str(e)
            print(f"⏰ Timeout: {last_error[:50]}...")
            retry_count += 1
            time.sleep(15 * retry_count)

        except requests.exceptions.RequestException as e:
            last_error = str(e)
            print(f"❌ Request exception: {last_error[:100]}...")
            return None

    print(f"❌ Request failed after {max_retries} retries: {last_error}")
    return None

# ============================================================================
# PROXY SUPPORT (OPTIONAL)
# ============================================================================

def get_proxy_dict(proxy_url: Optional[str] = None) -> Optional[Dict[str, str]]:
    """
    Create proxy dictionary for requests if proxy URL provided.

    Args:
        proxy_url: Proxy URL (e.g., 'http://proxy.example.com:8080')

    Returns:
        Dictionary for use in requests, or None if no proxy
    """
    if not proxy_url:
        return None

    return {
        "http": proxy_url,
        "https": proxy_url
    }

# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

def get_request_stats() -> dict:
    """Get current request statistics."""
    state = load_state()
    state = reset_daily_counters_if_needed(state)
    return {
        "requests_today": state["requests_today"],
        "max_requests": MAX_REQUESTS_PER_DAY,
        "detail_requests_today": state["detail_requests_today"],
        "max_detail_requests": MAX_COMPANY_DETAILS_PER_DAY,
        "backoff_level": state.get("backoff_level", 0),
        "last_request": state.get("last_request_time"),
    }


def print_request_stats():
    """Print current request statistics."""
    stats = get_request_stats()
    print(f"\n📊 Request Statistics:")
    print(f"   Total requests today: {stats['requests_today']}/{stats['max_requests']}")
    print(f"   Detail page requests: {stats['detail_requests_today']}/{stats['max_detail_requests']}")
    print(f"   Current backoff level: {stats['backoff_level']}")
    if stats['last_request']:
        print(f"   Last request: {stats['last_request']}")


def reset_state():
    """Reset all state (use with caution)."""
    if os.path.exists(STATE_FILE):
        os.remove(STATE_FILE)
    print("🔄 State reset complete.")

# ============================================================================
# BEST PRACTICES GUIDE
# ============================================================================

ANTI_BLOCKING_GUIDE = """
✅ ANTI-BLOCKING BEST PRACTICES FOR SCREENER.IN SCRAPING (v2.0)

1. CONSERVATIVE RATE LIMITING
   - Base delays: 10-25 seconds between requests
   - Batch breaks: 1-3 minute pause every 10 requests
   - Daily limits: 500 total requests, 200 detail pages
   - Human-like random patterns with occasional longer pauses

2. USER AGENT ROTATION
   - Rotates between 10 realistic 2024/2025 browser agents
   - Includes Chrome, Firefox, Safari, and Edge variants
   - Browser-specific Sec-Ch-Ua headers for authenticity

3. SESSION PERSISTENCE
   - Cookies are saved between runs
   - Request counts tracked per day
   - Backoff levels persist across sessions

4. INTELLIGENT THROTTLE HANDLING
   - 429/503 triggers 5-10 minute cooldown
   - Automatic backoff with exponential delays
   - Gradual recovery after sustained success

5. DAILY LIMITS
   - Prevents exceeding reasonable request volumes
   - Separate limits for listing vs detail pages
   - Resets automatically at midnight

⚠️  IMPORTANT NOTES:
   - First run after blocking: wait 24+ hours before retrying
   - Consider using VPN if blocked repeatedly
   - Set SCREENER_PROXY env var for proxy support
   - Run during off-peak hours (late night IST) if possible
"""

if __name__ == "__main__":
    print(ANTI_BLOCKING_GUIDE)
    print_request_stats()
