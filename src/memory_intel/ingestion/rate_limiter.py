"""Thread-safe per-source token-bucket / minimum-interval rate limiter."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class _BucketState:
    min_interval_s: float
    burst: int
    tokens: float
    last_refill: float


class RateLimiter:
    """Per-source rate limiter using a monotonic clock and injectable sleep.

    Each source has an independent token bucket with capacity ``burst`` and
    refill rate ``1.0 / min_interval_s`` tokens per second. With ``burst=1``
    (default), this behaves as a strict minimum-interval limiter.
    """

    def __init__(
        self,
        default_min_interval_s: float = 1.0,
        default_burst: int = 1,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if default_min_interval_s < 0:
            raise ValueError("default_min_interval_s must be non-negative")
        if default_burst < 1:
            raise ValueError("default_burst must be >= 1")
        self._default_min_interval_s = float(default_min_interval_s)
        self._default_burst = int(default_burst)
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._buckets: dict[str, _BucketState] = {}

    def configure(self, source_id: str, min_interval_s: float, burst: int = 1) -> None:
        """Set or update the rate-limit configuration for a specific source."""
        if min_interval_s < 0:
            raise ValueError("min_interval_s must be non-negative")
        if burst < 1:
            raise ValueError("burst must be >= 1")
        with self._lock:
            now = self._clock()
            self._buckets[source_id] = _BucketState(
                min_interval_s=float(min_interval_s),
                burst=int(burst),
                tokens=float(burst),
                last_refill=now,
            )

    def acquire(self, source_id: str, min_interval_s: float | None = None) -> float:
        """Acquire one request token for ``source_id``, sleeping if needed.

        Returns the total seconds waited (0.0 if a token was immediately available).
        """
        total_wait = 0.0
        while True:
            with self._lock:
                now = self._clock()
                bucket = self._buckets.get(source_id)
                if bucket is None:
                    interval = (
                        self._default_min_interval_s
                        if min_interval_s is None
                        else float(min_interval_s)
                    )
                    if interval < 0:
                        raise ValueError("min_interval_s must be non-negative")
                    bucket = _BucketState(
                        min_interval_s=interval,
                        burst=self._default_burst,
                        tokens=float(self._default_burst),
                        last_refill=now,
                    )
                    self._buckets[source_id] = bucket
                elif min_interval_s is not None and min_interval_s != bucket.min_interval_s:
                    if min_interval_s < 0:
                        raise ValueError("min_interval_s must be non-negative")
                    bucket.min_interval_s = float(min_interval_s)

                if bucket.min_interval_s == 0:
                    return total_wait

                elapsed = max(0.0, now - bucket.last_refill)
                refill = elapsed / bucket.min_interval_s
                bucket.tokens = min(float(bucket.burst), bucket.tokens + refill)
                bucket.last_refill = now

                if bucket.tokens >= 1.0:
                    bucket.tokens -= 1.0
                    return total_wait

                deficit = 1.0 - bucket.tokens
                wait_s = deficit * bucket.min_interval_s

            self._sleep(wait_s)
            total_wait += wait_s
