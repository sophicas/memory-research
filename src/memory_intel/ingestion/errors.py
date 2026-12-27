"""Typed exceptions for source ingestion, gating, rate limiting, and raw storage."""

from __future__ import annotations


class IngestionError(Exception):
    """Base exception for all ingestion-layer errors."""


class BlockedSourceError(IngestionError):
    """Raised when a source is blocked by rights/config or missing required credentials."""

    def __init__(self, source_id: str, reason: str) -> None:
        self.source_id = source_id
        self.reason = reason
        super().__init__(f"Source '{source_id}' is blocked: {reason}")


class GateNotApprovedError(IngestionError):
    """Raised when live ingestion is attempted while Gate 1 approval is not enabled."""

    def __init__(self, source_id: str, reason: str = "live_ingestion_enabled is false") -> None:
        self.source_id = source_id
        self.reason = reason
        super().__init__(f"Gate 1 not approved for live fetch on '{source_id}': {reason}")


class RateLimitError(IngestionError):
    """Raised when a source rate limit is hit and retries are exhausted."""

    def __init__(
        self,
        source_id: str,
        message: str = "Rate limit exceeded",
        *,
        status_code: int | None = 429,
        retry_after_s: float | None = None,
    ) -> None:
        self.source_id = source_id
        self.status_code = status_code
        self.retry_after_s = retry_after_s
        super().__init__(f"Rate limit error for '{source_id}': {message}")


class AdapterFetchError(IngestionError):
    """Raised when an adapter encounters an HTTP, transport, or parse failure."""

    def __init__(
        self,
        source_id: str,
        message: str,
        *,
        status_code: int | None = None,
        url: str | None = None,
    ) -> None:
        self.source_id = source_id
        self.status_code = status_code
        self.url = url
        detail = f"Adapter fetch failed for '{source_id}'"
        if status_code is not None:
            detail += f" (HTTP {status_code})"
        detail += f": {message}"
        super().__init__(detail)


class RawArtifactExistsError(IngestionError):
    """Raised when attempting to overwrite an immutable raw artifact or sidecar."""

    def __init__(self, path: str) -> None:
        self.path = path
        super().__init__(f"Immutable raw artifact already exists and cannot be overwritten: {path}")
