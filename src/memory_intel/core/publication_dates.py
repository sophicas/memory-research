"""Source-aware publication month bounds and lag-adjusted defaults."""

from __future__ import annotations

import calendar
import re
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from memory_intel.core.constants import CONFIG_DIR, load_yaml

_MONTH_RE = re.compile(r"^20[0-9]{2}-(0[1-9]|1[0-2])$")


def _as_date(now: date | datetime | None = None) -> date:
    if now is None:
        return datetime.now(UTC).date()
    if isinstance(now, datetime):
        return (now.astimezone(UTC) if now.tzinfo is not None else now).date()
    return now


def is_valid_month(value: str) -> bool:
    """Return True if ``value`` is a ``YYYY-MM`` month in 2000-2099."""
    return isinstance(value, str) and bool(_MONTH_RE.fullmatch(value))


def latest_completed_month(now: date | datetime | None = None) -> str:
    """Return the latest calendar month strictly before ``now`` (UTC)."""
    today = _as_date(now)
    year, month = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
    return f"{year:04d}-{month:02d}"


def source_expected_lag_days(source_id: str, *, config_dir: Path | None = None) -> int | None:
    """Read non-negative integer ``expected_lag_days`` from ``config/sources/<source_id>.yaml``."""
    path = (config_dir or CONFIG_DIR) / "sources" / f"{source_id}.yaml"
    if not path.is_file():
        return None
    raw = load_yaml(path).get("expected_lag_days")
    return raw if type(raw) is int and raw >= 0 else None


def default_publication_month(
    source_ids: str | Iterable[str],
    *,
    now: date | datetime | None = None,
    config_dir: Path | None = None,
) -> str:
    """Return the latest completed month whose end date plus source lag has elapsed.

    When multiple source IDs are supplied, the maximum (most conservative)
    ``expected_lag_days`` is used. Raises ``ValueError`` if any requested source
    lacks a configured integer ``expected_lag_days``.
    """
    ids = (source_ids,) if isinstance(source_ids, str) else tuple(source_ids)
    if not ids:
        raise ValueError("At least one source_id is required")
    lags: list[int] = []
    for source_id in ids:
        lag = source_expected_lag_days(source_id, config_dir=config_dir)
        if lag is None:
            raise ValueError(f"No configured expected_lag_days for source {source_id!r}")
        lags.append(lag)
    lag_days = max(lags)
    today = _as_date(now)
    candidate = latest_completed_month(today)
    year, month = int(candidate[:4]), int(candidate[5:7])
    while True:
        last_day = date(year, month, calendar.monthrange(year, month)[1])
        if last_day + timedelta(days=lag_days) <= today:
            return f"{year:04d}-{month:02d}"
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
