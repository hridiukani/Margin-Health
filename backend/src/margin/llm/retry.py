"""Classify API errors and decide whether, and how long, to wait before retrying.

Works on any SDK exception with `status_code` and `response.headers` (the
OpenAI and Anthropic SDKs both raise these), so it needs no vendor imports.

- 429 per-minute limits: wait for retry-after (or the "try again in" hint), then retry.
- 429 daily limits (tokens/requests per day, or a very long retry-after): stop with
  DailyLimitError so long runs can end cleanly and resume later.
- 5xx and connection/timeout errors: exponential backoff.
- Anything else: not retryable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

RETRYABLE_STATUS = {408, 409, 500, 502, 503, 504}
TRANSIENT_ERROR_NAMES = {"APIConnectionError", "APITimeoutError"}
# A rate limit that needs longer than this to reset is treated as a daily limit.
DAILY_THRESHOLD_S = 120.0
DAILY_PATTERN = re.compile(r"per day|\b(TPD|RPD)\b", re.IGNORECASE)
TRY_AGAIN_PATTERN = re.compile(r"try again in ((?:\d+(?:\.\d+)?(?:ms|h|m|s))+)", re.IGNORECASE)
DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)(ms|h|m|s)")


def parse_duration(value: Any) -> float | None:
    """Seconds from '3', '2.5', '7.66s', '2m59.5s', '1h2m', or '250ms'. None if unparseable."""
    if value is None:
        return None
    text = str(value).strip().lower()
    try:
        return float(text)
    except ValueError:
        pass
    parts = DURATION_PART.findall(text)
    if not parts or "".join(n + u for n, u in parts) != text:
        return None
    scale = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}
    return sum(float(n) * scale[u] for n, u in parts)


@dataclass(frozen=True)
class RetryDecision:
    retryable: bool
    daily_limit: bool = False
    retry_after_s: float | None = None


def _header(exc: Exception, name: str) -> str | None:
    headers = getattr(getattr(exc, "response", None), "headers", None)
    if headers is None:
        return None
    try:
        return headers.get(name)
    except AttributeError:
        return None


def classify(exc: Exception) -> RetryDecision:
    status = getattr(exc, "status_code", None)
    message = str(exc)
    if status == 429:
        retry_after = parse_duration(_header(exc, "retry-after"))
        if retry_after is None:
            hint = TRY_AGAIN_PATTERN.search(message)
            retry_after = parse_duration(hint.group(1)) if hint else None
        daily = bool(DAILY_PATTERN.search(message)) or (retry_after is not None and retry_after > DAILY_THRESHOLD_S)
        return RetryDecision(retryable=True, daily_limit=daily, retry_after_s=retry_after)
    if status in RETRYABLE_STATUS or type(exc).__name__ in TRANSIENT_ERROR_NAMES:
        return RetryDecision(retryable=True)
    return RetryDecision(retryable=False)


@dataclass(frozen=True)
class RetryPolicy:
    max_retries: int = 6
    base_delay_s: float = 2.0
    max_delay_s: float = 90.0

    def delay(self, attempt: int, decision: RetryDecision) -> float:
        """Seconds to wait before retry number `attempt` (0-based)."""
        if decision.retry_after_s is not None:
            return min(decision.retry_after_s + 0.5, self.max_delay_s)
        return min(self.base_delay_s * 2**attempt, self.max_delay_s)
