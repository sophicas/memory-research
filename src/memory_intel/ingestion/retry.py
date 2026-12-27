"""Exponential backoff with jitter and Retry-After support for HTTP requests."""

from __future__ import annotations

import email.utils
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from memory_intel.ingestion.errors import AdapterFetchError, RateLimitError

RETRYABLE_STATUS_CODES: tuple[int, ...] = (429, 500, 502, 503, 504)
_SENSITIVE_QUERY_PARAMS: frozenset[str] = frozenset(
    {
        "key",
        "api_key",
        "apikey",
        "token",
        "access_token",
        "auth_token",
        "bearer",
        "subscription-key",
        "subscription_key",
        "ocp-apim-subscription-key",
        "secret",
        "client_secret",
        "password",
        "pass",
        "sig",
        "signature",
    }
)


def redact_url_query(url: str) -> str:
    """Redact sensitive query parameter values from a URL before logging or error attachment."""
    parts = urlsplit(url)
    if not parts.query:
        return url
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    redacted = [
        (k, "REDACTED" if k.lower() in _SENSITIVE_QUERY_PARAMS else v)
        for k, v in pairs
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(redacted), parts.fragment))


@dataclass(frozen=True)
class RetryPolicy:
    """Configuration for retry attempts and exponential backoff."""

    max_attempts: int = 3
    base_delay_s: float = 0.5
    max_delay_s: float = 30.0
    jitter_ratio: float = 0.25
    retryable_statuses: tuple[int, ...] = RETRYABLE_STATUS_CODES

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if self.base_delay_s < 0:
            raise ValueError("base_delay_s must be >= 0")
        if self.max_delay_s < 0:
            raise ValueError("max_delay_s must be >= 0")
        if not 0.0 <= self.jitter_ratio <= 1.0:
            raise ValueError("jitter_ratio must be in [0.0, 1.0]")


def parse_retry_after(header_value: str | None, *, now: datetime | None = None) -> float | None:
    """Parse an HTTP Retry-After header (delta-seconds or HTTP-date).

    Returns delay in seconds (>= 0.0), or ``None`` if absent or unparseable.
    """
    if not header_value:
        return None
    raw = header_value.strip()
    if not raw:
        return None

    try:
        seconds = float(raw)
    except ValueError:
        seconds = None

    if seconds is not None:
        return max(0.0, seconds)

    try:
        parsed_dt = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None

    if parsed_dt.tzinfo is None:
        parsed_dt = parsed_dt.replace(tzinfo=UTC)
    reference = now if now is not None else datetime.now(UTC)
    if reference.tzinfo is None:
        reference = reference.replace(tzinfo=UTC)
    return max(0.0, (parsed_dt - reference).total_seconds())


def compute_backoff_delay(
    attempt: int,
    policy: RetryPolicy,
    *,
    retry_after_s: float | None = None,
    rng: random.Random | None = None,
) -> float:
    """Compute delay before retrying after failed ``attempt`` (1-indexed).

    If ``retry_after_s`` is provided, it is honored (clamped to ``max_delay_s``).
    Otherwise computes ``base_delay_s * 2^(attempt - 1)`` plus bounded jitter.
    """
    if retry_after_s is not None:
        return min(max(0.0, retry_after_s), policy.max_delay_s)

    exp_delay = min(policy.base_delay_s * (2 ** max(0, attempt - 1)), policy.max_delay_s)
    if policy.jitter_ratio == 0.0 or exp_delay == 0.0:
        return exp_delay

    generator = rng if rng is not None else random
    jitter_span = exp_delay * policy.jitter_ratio
    jitter = generator.uniform(-jitter_span, jitter_span)
    return min(max(0.0, exp_delay + jitter), policy.max_delay_s)


def execute_with_retry(
    source_id: str,
    fn: Callable[[], httpx.Response],
    policy: RetryPolicy | None = None,
    *,
    sleep: Callable[[float], None] = time.sleep,
    rng: random.Random | None = None,
    now_fn: Callable[[], datetime] | None = None,
) -> httpx.Response:
    """Execute an HTTP request callable with retry, backoff, and Retry-After handling."""
    cfg = policy if policy is not None else RetryPolicy()
    last_error: Exception | None = None

    for attempt in range(1, cfg.max_attempts + 1):
        try:
            response = fn()
        except httpx.TransportError as exc:
            last_error = exc
            if attempt >= cfg.max_attempts:
                raise AdapterFetchError(
                    source_id,
                    f"Transport error after {attempt} attempts: {exc}",
                ) from exc
            delay = compute_backoff_delay(attempt, cfg, rng=rng)
            sleep(delay)
            continue

        status = response.status_code
        if status not in cfg.retryable_statuses:
            return response

        retry_after_raw = response.headers.get("Retry-After")
        now_dt = now_fn() if now_fn is not None else None
        retry_after_s = (
            parse_retry_after(retry_after_raw, now=now_dt) if status in (429, 503) else None
        )

        if attempt >= cfg.max_attempts:
            if status == 429:
                raise RateLimitError(
                    source_id,
                    f"HTTP 429 after {attempt} attempts",
                    status_code=429,
                    retry_after_s=retry_after_s,
                )
            raise AdapterFetchError(
                source_id,
                f"Retryable HTTP {status} persisted after {attempt} attempts",
                status_code=status,
                url=(
                    redact_url_query(str(response.request.url))
                    if response.request is not None
                    else None
                ),
            )

        delay = compute_backoff_delay(attempt, cfg, retry_after_s=retry_after_s, rng=rng)
        sleep(delay)

    # Defensive fallback (unreachable given loop bounds).
    raise AdapterFetchError(source_id, f"Request failed: {last_error}")
