"""Client-side throttling to stay under tokens-per-minute and requests-per-minute limits.

A sliding 60-second window of (time, tokens) entries. Before a call we reserve
an estimate; after the call the reservation is corrected to the real usage.
If a call would exceed a limit we sleep until the oldest entry leaves the window.
Thread-safe: concurrent callers (e.g. API requests) queue behind one lock.
"""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from typing import Callable

# English prose averages about 4 characters per token; 3.5 errs on the high side.
CHARS_PER_TOKEN = 3.5


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


class Reservation:
    """One request's slot in the window. settle() replaces the estimate with real usage."""

    def __init__(self, at: float, tokens: int):
        self.at = at
        self.tokens = tokens

    def settle(self, actual_tokens: int) -> None:
        self.tokens = actual_tokens


class RateLimiter:
    def __init__(
        self,
        tokens_per_minute: int | None = None,
        requests_per_minute: int | None = None,
        *,
        window_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.tpm = tokens_per_minute
        self.rpm = requests_per_minute
        self.window_s = window_s
        self.clock = clock
        self.sleep = sleep
        self._entries: deque[Reservation] = deque()
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self.tpm or self.rpm)

    def _prune(self, now: float) -> None:
        while self._entries and self._entries[0].at <= now - self.window_s:
            self._entries.popleft()

    def tokens_in_window(self) -> int:
        with self._lock:
            self._prune(self.clock())
            return sum(e.tokens for e in self._entries)

    def acquire(self, tokens: int) -> tuple[Reservation, float]:
        """Wait until `tokens` fit in the window, then reserve them. Returns (reservation, seconds waited)."""
        with self._lock:  # waiting while holding the lock serializes callers, which is what we want
            return self._acquire(tokens)

    def _acquire(self, tokens: int) -> tuple[Reservation, float]:
        waited = 0.0
        while True:
            now = self.clock()
            self._prune(now)
            used = sum(e.tokens for e in self._entries)
            # A single call bigger than the whole budget is allowed once the window is empty.
            tokens_ok = not self.tpm or used + tokens <= self.tpm or not self._entries
            requests_ok = not self.rpm or len(self._entries) < self.rpm
            if tokens_ok and requests_ok:
                reservation = Reservation(now, tokens)
                self._entries.append(reservation)
                return reservation, waited
            delay = max(self._entries[0].at + self.window_s - now, 0.0) + 0.05
            self.sleep(delay)
            waited += delay
