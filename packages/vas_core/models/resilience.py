"""Rate limiting (40 RPM default), concurrency caps, circuit breaker, and backoff helpers."""

from __future__ import annotations

import asyncio
import random
import time
from collections import deque
from dataclasses import dataclass, field


class ProviderRateLimiter:
    """Sliding-window per-provider RPM limiter and concurrency semaphore."""

    def __init__(self, rpm_cap: int = 40, max_concurrency: int = 4) -> None:
        self.rpm_cap = max(1, rpm_cap)
        self._timestamps: deque[float] = deque()
        self._semaphore = asyncio.Semaphore(max(1, max_concurrency))
        self._lock = asyncio.Lock()

    def _prune(self, now: float) -> None:
        cutoff = now - 60.0
        while self._timestamps and self._timestamps[0] < cutoff:
            self._timestamps.popleft()

    @property
    def current_rpm(self) -> int:
        self._prune(time.monotonic())
        return len(self._timestamps)

    async def acquire(self) -> tuple[bool, float]:
        """Try to claim a request slot; returns (allowed, retry_after_seconds)."""
        async with self._lock:
            now = time.monotonic()
            self._prune(now)
            if len(self._timestamps) >= self.rpm_cap:
                oldest = self._timestamps[0]
                wait_for = max(0.1, 60.0 - (now - oldest))
                return False, wait_for
            self._timestamps.append(now)
            return True, 0.0

    @property
    def semaphore(self) -> asyncio.Semaphore:
        return self._semaphore


@dataclass
class CircuitBreaker:
    failure_threshold: int = 3
    recovery_timeout_seconds: float = 30.0
    state: str = "closed"
    consecutive_failures: int = 0
    opened_at: float = 0.0
    total_requests: int = 0
    total_errors: int = 0
    last_error: str = ""
    history: list[str] = field(default_factory=list)

    def allow_request(self) -> bool:
        if self.state == "closed":
            return True
        if self.state == "open":
            if (time.monotonic() - self.opened_at) >= self.recovery_timeout_seconds:
                self.state = "half_open"
                return True
            return False
        # half_open allows a single probe
        return True

    def record_success(self) -> None:
        self.total_requests += 1
        self.consecutive_failures = 0
        self.state = "closed"

    def record_failure(self, reason: str) -> None:
        self.total_requests += 1
        self.total_errors += 1
        self.consecutive_failures += 1
        self.last_error = reason
        if self.consecutive_failures >= self.failure_threshold:
            self.state = "open"
            self.opened_at = time.monotonic()


def compute_backoff_seconds(
    attempt: int,
    *,
    retry_after: float | None = None,
    base: float = 0.15,
    cap: float = 4.0,
) -> float:
    if retry_after is not None and retry_after > 0:
        return min(retry_after, cap)
    delay = min(cap, base * (2 ** max(0, attempt)))
    jitter = random.uniform(0.0, delay * 0.25)
    return delay + jitter
