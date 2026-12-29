"""Base adapter contract, SourceConfig/FetchResult dataclasses, and Gate-1 guards."""

from __future__ import annotations

import os
import time
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import httpx

from memory_intel.ingestion.errors import (
    AdapterFetchError,
    BlockedSourceError,
    GateNotApprovedError,
)
from memory_intel.ingestion.rate_limiter import RateLimiter
from memory_intel.ingestion.raw_writer import RawArtifactRef, RawArtifactWriter
from memory_intel.ingestion.retry import RetryPolicy, execute_with_retry, redact_url_query


def utc_now_rfc3339() -> str:
    """Return the current UTC timestamp formatted as RFC 3339 with 'Z'."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class SourceConfig:
    """Parsed configuration for a single source from ``config/sources/**/*.yaml``."""

    source_id: str
    module: str
    status: str
    approval_status: str | None
    url: str
    authority_tier: int | None
    api_key_requirements: str | None
    rate_limits: str | None
    expected_lag_days: int | None
    rights_decision_status: str | None = None
    rights_items: dict[str, str] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> SourceConfig:
        source_id = str(data["source_id"])
        rights_raw = data.get("rights_checklist")
        rights_decision: str | None = None
        rights_items: dict[str, str] = {}
        if isinstance(rights_raw, Mapping):
            raw_decision = rights_raw.get("decision_status")
            if raw_decision is not None:
                rights_decision = str(raw_decision).strip().lower()
            raw_items = rights_raw.get("items")
            if isinstance(raw_items, Mapping):
                for k, v in raw_items.items():
                    if isinstance(v, Mapping) and v.get("status") is not None:
                        rights_items[str(k)] = str(v["status"]).strip().lower()
                    elif isinstance(v, str):
                        rights_items[str(k)] = v.strip().lower()

        return cls(
            source_id=source_id,
            module=str(data.get("module", "unknown")),
            status=str(data.get("status", "candidate")).strip().lower(),
            approval_status=(
                str(data["approval_status"]).strip().lower()
                if data.get("approval_status") is not None
                else None
            ),
            url=str(data.get("url", "")),
            authority_tier=(
                int(data["authority_tier"])
                if isinstance(data.get("authority_tier"), int)
                else None
            ),
            api_key_requirements=(
                str(data["api_key_requirements"])
                if data.get("api_key_requirements") is not None
                else None
            ),
            rate_limits=(
                str(data["rate_limits"]) if data.get("rate_limits") is not None else None
            ),
            expected_lag_days=(
                int(data["expected_lag_days"])
                if isinstance(data.get("expected_lag_days"), int)
                else None
            ),
            rights_decision_status=rights_decision,
            rights_items=rights_items,
            raw=dict(data),
        )

    @property
    def is_blocked(self) -> bool:
        return (
            self.status == "blocked"
            or self.approval_status == "blocked"
            or self.rights_decision_status in {"denied", "blocked"}
        )


def _is_literal_true(value: Any) -> bool:
    """Return True only for literal Python bool True (rejects strings like 'false' or 'true')."""
    return type(value) is bool and value is True


def check_global_gate(app_config: Mapping[str, Any] | None, *, source_id: str = "*") -> None:
    """Verify both global Gate-1 flags are literal boolean True."""
    gate = (app_config or {}).get("gate_status")
    if not isinstance(gate, Mapping):
        raise GateNotApprovedError(source_id, "gate_status missing or invalid (Gate 1 stop)")
    live_enabled = gate.get("live_ingestion_enabled")
    gate_1_approved = gate.get("gate_1_approved")
    if not _is_literal_true(gate_1_approved):
        raise GateNotApprovedError(
            source_id,
            f"gate_status.gate_1_approved must be literal boolean True (got {gate_1_approved!r})",
        )
    if not _is_literal_true(live_enabled):
        raise GateNotApprovedError(
            source_id,
            f"gate_status.live_ingestion_enabled must be literal boolean True (got {live_enabled!r})",
        )


def enforce_source_access(
    config: SourceConfig,
    app_config: Mapping[str, Any] | None,
    *,
    operation: str = "automated_access",
    synthetic_mode: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> None:
    """Single authoritative policy for source rights, Gate 1 flags, and mock transports (A02)."""
    if config.is_blocked:
        raise BlockedSourceError(
            config.source_id,
            f"status={config.status!r}, approval_status={config.approval_status!r}, "
            f"rights_decision_status={config.rights_decision_status!r}",
        )

    is_mock_transport = isinstance(transport, httpx.MockTransport)

    # In synthetic mode, reject ordinary network transports (only None or MockTransport allowed).
    if synthetic_mode:
        if transport is not None and not is_mock_transport:
            raise GateNotApprovedError(
                config.source_id,
                f"Non-mock transport {type(transport).__name__} is forbidden in synthetic mode.",
            )
        return

    # An explicit httpx.MockTransport is offline test execution; live HTTP requires full approval.
    if is_mock_transport:
        return

    # 1. Both global Gate-1 flags must be literal boolean True.
    check_global_gate(app_config, source_id=config.source_id)

    # 2. Nested rights_checklist.decision_status must explicitly be 'permitted'.
    if config.rights_decision_status != "permitted":
        raise GateNotApprovedError(
            config.source_id,
            f"rights_checklist.decision_status={config.rights_decision_status!r} is not 'permitted'",
        )

    # 3. Legacy top-level approval_status (if present) must not contradict rights clearance.
    if config.approval_status is not None and config.approval_status != "approved":
        raise GateNotApprovedError(
            config.source_id,
            f"approval_status={config.approval_status!r} conflicts with live access approval",
        )

    # 4. Operation-specific rights item (when declared) must be explicitly 'permitted'.
    if operation in config.rights_items:
        op_status = config.rights_items[operation]
        if op_status != "permitted":
            raise GateNotApprovedError(
                config.source_id,
                f"rights_checklist.items.{operation}.status={op_status!r} is not 'permitted'",
            )


@dataclass(frozen=True)
class FetchResult:
    """Result returned by an adapter fetch operation."""

    source_id: str
    vintage: str
    url: str
    params: dict[str, Any]
    http_status: int | None
    content_type: str | None
    body: bytes
    retrieved_at: str
    is_synthetic: bool
    records: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    next_cursor: str | None = None
    next_position: int | None = None
    has_more: bool = False


class BaseSourceAdapter(ABC):
    """Abstract base class for all read-only source adapters.

    Enforces rights/blocked guards and Gate-1 approval before any live HTTP
    request is issued. Offline tests pass an ``httpx.MockTransport`` or set
    ``synthetic_mode=True``.
    """

    source_id: str = ""
    default_min_interval_s: float = 1.0
    requires_api_key_env: str | None = None
    default_ext: str = "json"
    user_agent: str = "memory-intel/0.1 (local-research; read-only)"

    def __init__(
        self,
        config: SourceConfig,
        *,
        app_config: Mapping[str, Any] | None = None,
        transport: httpx.BaseTransport | None = None,
        rate_limiter: RateLimiter | None = None,
        retry_policy: RetryPolicy | None = None,
        raw_writer: RawArtifactWriter | None = None,
        env: Mapping[str, str] | None = None,
        synthetic_mode: bool = False,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        timeout_s: float = 30.0,
    ) -> None:
        self.config = config
        self.app_config = dict(app_config) if app_config is not None else {}
        self.transport = transport
        self.synthetic_mode = synthetic_mode
        self._sleep = sleep
        self._clock = clock
        self.rate_limiter = (
            rate_limiter
            if rate_limiter is not None
            else RateLimiter(
                default_min_interval_s=self.default_min_interval_s,
                clock=clock,
                sleep=sleep,
            )
        )
        self.retry_policy = retry_policy if retry_policy is not None else RetryPolicy()
        self.raw_writer = raw_writer
        self.env = env if env is not None else os.environ
        self.timeout_s = timeout_s

    @property
    def is_mocked_or_synthetic(self) -> bool:
        """True only when using an explicit offline ``httpx.MockTransport``."""
        return isinstance(self.transport, httpx.MockTransport)

    def _get_env(self, name: str) -> str | None:
        value = self.env.get(name)
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None

    def _require_env_var(self, name: str, reason: str | None = None) -> str:
        value = self._get_env(name)
        if not value:
            msg = reason or f"Required environment variable '{name}' is not configured"
            raise BlockedSourceError(self.config.source_id, msg)
        return value

    def enforce_live_guards(self, *, operation: str = "automated_access") -> None:
        """Enforce blocked-source, rights-checklist, and Gate-1 guards before network access."""
        enforce_source_access(
            self.config,
            self.app_config,
            operation=operation,
            synthetic_mode=False,
            transport=self.transport,
        )

    def _http_get(
        self,
        url: str,
        *,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        session_home: str | None = None,
    ) -> httpx.Response:
        """Perform a rate-limited, retried HTTP GET after enforcing guards."""
        self.enforce_live_guards()
        self.rate_limiter.acquire(self.config.source_id, self.default_min_interval_s)

        req_headers = {"User-Agent": self.user_agent}
        if headers:
            req_headers.update(headers)

        def _do_request() -> httpx.Response:
            with httpx.Client(transport=self.transport, timeout=self.timeout_s) as client:
                if session_home:
                    home = client.get(session_home, headers={"User-Agent": self.user_agent}, follow_redirects=True)
                    home.raise_for_status()
                    self.rate_limiter.acquire(self.config.source_id, self.default_min_interval_s)
                return client.get(url, params=params, headers=req_headers, follow_redirects=bool(session_home))

        response = execute_with_retry(
            self.config.source_id,
            _do_request,
            self.retry_policy,
            sleep=self._sleep,
        )
        if response.status_code >= 400:
            raise AdapterFetchError(
                self.config.source_id,
                f"HTTP {response.status_code} response",
                status_code=response.status_code,
                url=redact_url_query(url),
            )
        return response

    @abstractmethod
    def fetch(self, vintage: str, **kwargs: Any) -> FetchResult:
        """Fetch raw payload and parse records for the given vintage."""

    @abstractmethod
    def parse(self, raw_bytes: bytes, **kwargs: Any) -> list[dict[str, Any]]:
        """Parse raw bytes into normalized adapter-level record dicts."""

    def fetch_and_store(
        self,
        vintage: str,
        artifact_id: str,
        *,
        ext: str | None = None,
        **kwargs: Any,
    ) -> tuple[FetchResult, RawArtifactRef | None]:
        """Fetch data and persist the raw bytes + sidecar if a ``raw_writer`` is configured."""
        result = self.fetch(vintage, **kwargs)
        if self.raw_writer is None:
            return result, None
        ref = self.raw_writer.write(
            source_id=result.source_id,
            vintage=result.vintage,
            artifact_id=artifact_id,
            ext=ext or self.default_ext,
            payload=result.body,
            url=result.url,
            params=result.params,
            http_status=result.http_status,
            content_type=result.content_type,
            retrieved_at=result.retrieved_at,
            is_synthetic=result.is_synthetic,
        )
        return result, ref
