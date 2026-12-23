"""Per-user limits. In memory: the app runs as one machine."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, per_hour: int, clock=time.monotonic) -> None:
        self.per_hour, self.clock = per_hour, clock
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, user: str) -> bool:
        now = self.clock()
        with self._lock:
            for key in [k for k, q in self._hits.items() if q and now - q[-1] > 3600]:
                del self._hits[key]
            hits = self._hits[user]
            while hits and now - hits[0] > 3600:
                hits.popleft()
            if len(hits) >= self.per_hour:
                return False
            hits.append(now)
            return True
