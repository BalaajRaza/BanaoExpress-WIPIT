"""
Per-provider throttling for free-tier limits (improve02 §4.2.6).

In-process and thread-safe. Daily counts reset at UTC midnight and on restart, which is acceptable for
a single-operator workstation: the provider's own 429 responses remain the source of truth and are honoured.
"""
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Deque, Dict, Optional, Tuple


class RateLimiter:
    def __init__(self):
        self._lock = threading.Lock()
        self._minute: Dict[str, Deque[float]] = {}
        self._day: Dict[str, Tuple[str, int]] = {}
        self._blocked_until: Dict[str, float] = {}

    @staticmethod
    def _today() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def check(self, provider: str, rpm: Optional[int], rpd: Optional[int]) -> Optional[str]:
        """Return a reason string if the provider must be skipped right now, else None (and count the call)."""
        now = time.monotonic()
        with self._lock:
            blocked = self._blocked_until.get(provider)
            if blocked and blocked > now:
                return f"rate limited for {int(blocked - now) + 1}s more"
            window = self._minute.setdefault(provider, deque())
            while window and now - window[0] > 60:
                window.popleft()
            if rpm and len(window) >= rpm:
                return f"per-minute limit ({rpm}) reached"
            day, count = self._day.get(provider, (self._today(), 0))
            if day != self._today():
                day, count = self._today(), 0
            if rpd and count >= rpd:
                return f"daily limit ({rpd}) reached"
            window.append(now)
            self._day[provider] = (day, count + 1)
            return None

    def seconds_until_free(self, provider: str, rpm: Optional[int]) -> float:
        """How long until a call could pass the per-minute window (or a temporary block) again."""
        now = time.monotonic()
        with self._lock:
            wait = 0.0
            blocked = self._blocked_until.get(provider)
            if blocked and blocked > now:
                wait = blocked - now
            window = self._minute.get(provider)
            if rpm and window and len(window) >= rpm:
                wait = max(wait, 60 - (now - window[0]))
            return max(0.0, wait)

    def block(self, provider: str, seconds: Optional[float]) -> None:
        with self._lock:
            self._blocked_until[provider] = time.monotonic() + max(1.0, float(seconds or 30.0))


rate_limiter = RateLimiter()
