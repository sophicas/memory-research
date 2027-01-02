"""Offline tests for dynamic publication limits, lag defaults, and rollovers."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone
import json
from pathlib import Path
import sys

import pytest
import yaml

from memory_intel.core.publication_dates import (
    default_publication_month,
    is_valid_month,
    latest_completed_month,
    source_expected_lag_days,
)
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration import asia, history
from memory_intel.orchestration.national import memory_label
from scripts import action_data, cli, refresh_national, review_world, watch_publications

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_latest_completed_month_year_and_timezone_rollover() -> None:
    assert latest_completed_month(date(2027, 1, 1)) == "2026-12"
    assert latest_completed_month(date(2027, 2, 1)) == "2027-01"
    # 2027-01-01T00:30+08:00 is 2026-12-31T16:30Z -> latest completed month is 2026-11.
    tz_plus_8 = timezone(timedelta(hours=8))
    assert latest_completed_month(datetime(2027, 1, 1, 0, 30, tzinfo=tz_plus_8)) == "2026-11"
    assert latest_completed_month(datetime(2027, 1, 1, 0, 30, tzinfo=UTC)) == "2026-12"


@pytest.mark.parametrize(
    "value,expected",
    [
        ("2026-10", True),
        ("2027-01", True),
        ("2026-1", False),
        ("2026-00", False),
        ("2026-13", False),
        ("1999-12", False),
        ("", False),
    ],
)
def test_is_valid_month(value: str, expected: bool) -> None:
    assert is_valid_month(value) is expected


@pytest.mark.parametrize(
    "source_id,now,expected",
    [
        # Conservative all-partner window, including the day before a boundary.
        ("trade_eurostat_comext", date(2026, 12, 28), "2026-08"),
        ("trade_eurostat_comext", date(2026, 12, 29), "2026-09"),
        ("trade_eurostat_comext", date(2027, 1, 2), "2026-09"),
        ("trade_eurostat_comext", date(2027, 1, 29), "2026-10"),
        ("trade_eurostat_comext", date(2027, 3, 1), "2026-11"),
        # US Census (expected_lag_days: 45)
        ("trade_us_census", date(2027, 1, 2), "2026-10"),
        ("trade_us_census", date(2027, 1, 14), "2026-11"),
        ("trade_us_census", date(2027, 2, 14), "2026-12"),
        # Japan e-Stat (expected_lag_days: 35)
        ("trade_jp_estat", date(2027, 1, 3), "2026-10"),
        ("trade_jp_estat", date(2027, 1, 4), "2026-11"),
        ("trade_jp_estat", date(2027, 2, 4), "2026-12"),
        ("trade_jp_estat", date(2027, 3, 7), "2027-01"),
        # Hong Kong C&SD (expected_lag_days: 40)
        ("trade_hk_csd", date(2027, 1, 8), "2026-10"),
        ("trade_hk_csd", date(2027, 1, 9), "2026-11"),
        # Singapore SingStat (expected_lag_days: 30)
        ("trade_sg_singstat", date(2027, 1, 2), "2026-11"),
        # Leap-year vs non-leap-year February boundary for 35-day lag
        ("trade_jp_estat", date(2027, 4, 3), "2027-01"),
        ("trade_jp_estat", date(2027, 4, 4), "2027-02"),
        ("trade_jp_estat", date(2028, 4, 3), "2028-01"),
        ("trade_jp_estat", date(2028, 4, 4), "2028-02"),
    ],
)
def test_default_publication_month_source_lags(source_id: str, now: date, expected: str) -> None:
    assert default_publication_month(source_id, now=now) == expected


def test_default_publication_month_uses_conservative_max_and_rejects_bad_config(tmp_path: Path) -> None:
    assert default_publication_month(("trade_us_census", "trade_jp_estat"), now=date(2027, 1, 10)) == "2026-10"
    assert default_publication_month(("trade_us_census", "trade_jp_estat"), now=date(2027, 1, 15)) == "2026-11"
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "zero.yaml").write_text("source_id: zero\nexpected_lag_days: 0\n", encoding="utf-8")
    (sources / "bool.yaml").write_text("source_id: bool\nexpected_lag_days: true\n", encoding="utf-8")
    (sources / "neg.yaml").write_text("source_id: neg\nexpected_lag_days: -1\n", encoding="utf-8")
    assert default_publication_month("zero", now=date(2027, 1, 1), config_dir=tmp_path) == "2026-12"
    for bad in ("missing", "bool", "neg"):
        assert source_expected_lag_days(bad, config_dir=tmp_path) is None
        with pytest.raises(ValueError, match="expected_lag_days"):
            default_publication_month(bad, now=date(2027, 1, 1), config_dir=tmp_path)


def test_action_data_dynamic_rollover_and_holds(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert action_data.months("2027-01", "2026-12", now=date(2027, 2, 1)) == ["2026-12", "2027-01"]
    with pytest.raises(ValueError, match="Unsupported publication range"):
        action_data.months("2027-01", "2026-12", now=date(2027, 1, 2))
    plan = action_data.windows("2013-01", "2027-01", jp_end="2027-02", now=date(2027, 3, 1))
    assert plan["US"][-1] == "2027-01" and plan["JP"][-1] == "2027-02"
    with pytest.raises(ValueError, match="No verified Japanese commodity tables"):
        action_data.japan_probes("2026-01", "2027-01", now=date(2027, 2, 1))

    # CLI omitted --end/--jp-end uses independent US and JP lags; explicit floor < 2026-10 still blocks shortening.
    seen: list[dict] = []
    fake_defaults = {"trade_us_census": "2026-10", "trade_jp_estat": "2026-11"}
    monkeypatch.setattr(
        action_data,
        "default_publication_month",
        lambda src: seen.append({"src": src}) or fake_defaults[src],
    )
    monkeypatch.setattr(action_data, "windows", lambda start, end, smoke, jp_end: seen.append(
        {"start": start, "end": end, "smoke": smoke, "jp_end": jp_end}
    ) or {})
    monkeypatch.setattr(action_data, "audit", lambda *a, **kw: None)
    monkeypatch.setattr(action_data, "verify_pair_inventory", lambda *a, **kw: None)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["action_data.py", "--start", "2022-01", "--smoke"])
    action_data.main()
    assert seen == [
        {"src": "trade_us_census"},
        {"src": "trade_jp_estat"},
        {"start": "2022-01", "end": "2026-10", "smoke": True, "jp_end": "2026-11"},
    ]

    seen.clear()
    monkeypatch.setattr(sys, "argv", ["action_data.py", "--start", "2022-01", "--end", "2026-10", "--smoke"])
    action_data.main()
    assert seen == [
        {"start": "2022-01", "end": "2026-10", "smoke": True, "jp_end": "2026-10"},
    ]

    monkeypatch.setattr(sys, "argv", ["action_data.py", "--start", "2022-01", "--end", "2026-09"])
    with pytest.raises(ValueError, match="Cannot shorten the published series"):
        action_data.main()


def test_refresh_national_independent_default_lags() -> None:
    assert refresh_national.resolve_reporter_ends(["US", "JP"], now=date(2027, 1, 10)) == {
        "US": "2026-10",
        "JP": "2026-11",
    }
    assert refresh_national.resolve_reporter_ends(["US", "JP"], now=date(2027, 2, 5)) == {
        "US": "2026-11",
        "JP": "2026-12",
    }
    assert refresh_national.resolve_reporter_ends(["US", "JP"], end="2026-10", now=date(2027, 2, 5)) == {
        "US": "2026-10",
        "JP": "2026-10",
    }


def test_refresh_national_rollover_and_bounds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("US_CENSUS_API_KEY", "offline-fixture")
    registry = build_default_registry()

    def empty_get(url, params, headers):
        return json.dumps([params["get"].split(",")]).encode()

    with pytest.raises(ValueError, match="Unsupported period"):
        refresh_national.build(tmp_path, "2027-01", "2027-02", ["US"], empty_get, registry, now=date(2027, 2, 1))
    with pytest.raises(ValueError, match="Unsupported period"):
        refresh_national.build(tmp_path, "2026-1", "2026-10", ["US"], empty_get, registry, now=date(2027, 1, 2))
    # Past hardcoded 2026-12 succeeds once the month is completed (fails only on empty panel response).
    with pytest.raises(ValueError, match="Incomplete US_202701"):
        refresh_national.build(
            tmp_path,
            "2027-01",
            "2027-01",
            ["US"],
            empty_get,
            registry,
            vintage="v20270215_000000",
            now=date(2027, 2, 1),
        )


def test_review_world_default_and_manual_override() -> None:
    assert review_world.resolve_month(None, now=date(2027, 1, 10)) == "2026-10"
    assert review_world.resolve_month("", now=date(2027, 1, 15)) == "2026-11"
    assert review_world.resolve_month("2026-10", now=date(2027, 3, 1)) == "2026-10"
    with pytest.raises(ValueError, match="Unsupported publication range"):
        review_world.resolve_month("2027-01", now=date(2027, 1, 2))


def test_history_and_cli_default_end_and_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parsed_default = cli.build_parser().parse_args(["refresh-history", "--allow-live"])
    assert parsed_default.end is None
    parsed_manual = cli.build_parser().parse_args(["refresh-history", "--allow-live", "--end", "2026-10"])
    assert parsed_manual.end == "2026-10"

    class FrozenDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2027, 1, 29, 12, 0, tzinfo=tz or UTC)

    monkeypatch.setattr(history, "datetime", FrozenDateTime)
    captured: list[str] = []

    def capture_month(src, now=None):
        month = default_publication_month(src, now=now)
        captured.append(f"{src}:{month}")
        return month

    monkeypatch.setattr(history, "RawArtifactWriter", lambda path: (_ for _ in ()).throw(RuntimeError("writer")))
    monkeypatch.setattr(history, "default_publication_month", capture_month)
    with pytest.raises(RuntimeError, match="writer"):
        history.build_history(tmp_path, allow_live=True, end=None)
    with pytest.raises(RuntimeError, match="writer"):
        history.build_history(tmp_path, allow_live=True, end="")
    assert captured == ["trade_eurostat_comext:2026-10", "trade_eurostat_comext:2026-10"]
    captured.clear()
    with pytest.raises(RuntimeError, match="writer"):
        history.build_history(tmp_path, allow_live=True, end="2026-10")
    assert captured == []
    with pytest.raises(ValueError, match="Invalid end month"):
        history.build_history(tmp_path, allow_live=True, end="2027-01")


def test_workflows_have_dynamic_defaults_and_unchanged_guards() -> None:
    for name, input_key in [("world.yml", "month"), ("comext.yml", "end"), ("data.yml", "end")]:
        text = (REPO_ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
        cfg = yaml.load(text, Loader=yaml.BaseLoader)
        assert list(cfg["on"]) == ["workflow_dispatch"]
        assert set(cfg["permissions"].values()) == {"read"}
        assert "UN_COMTRADE" not in text
        assert cfg["on"]["workflow_dispatch"]["inputs"][input_key]["required"] == "false"
        assert cfg["on"]["workflow_dispatch"]["inputs"][input_key]["default"] == ""
        assert "2026-10" not in text


def test_comtrade_and_japan_schedule_holds_preserved() -> None:
    import inspect

    assert inspect.signature(asia.build_asia).parameters["end"].default == "2026-10"
    refresh_asia_text = (REPO_ROOT / "scripts/refresh_asia.py").read_text(encoding="utf-8")
    assert 'default="2026-10"' in refresh_asia_text
    assert memory_label("trade_jp_estat", "export", "854232911", "", "2027-01") == "Unspecified ICs"


def test_scheduled_publication_watch_rollover() -> None:
    now = datetime(2027, 1, 2, tzinfo=UTC)
    assert watch_publications.months(now, 4) == ["2026-09", "2026-10", "2026-11", "2026-12"]
    assert watch_publications.months(now, 12)[0] == "2026-01"
    assert watch_publications.months(now, 12)[-1] == "2026-12"
