"""Regression tests for M01–M07 statistical and trade methodology fixes."""

from __future__ import annotations

from typing import Any

import pytest

from memory_intel.derived.indicators import (
    _build_fx_index,
    compute_hhi,
    compute_mom,
    compute_yoy,
)
from memory_intel.derived.metrics import (
    build_calendar_small_multiples,
    compute_coverage_counts,
    compute_mirror_counts,
    compute_trade_summary,
    resolve_disjoint_rows,
)


def _obs(
    obs_id: str,
    *,
    reporter: str = "KOR",
    partner: str = "USA",
    flow: str = "export",
    period: str = "2026-01",
    product: str = "854232",
    source_id: str = "trade_kr_customs",
    regime: str = "direct_only",
    usd: float | None = 100.0,
    status: str = "observed_positive",
    is_complete: bool | None = True,
    currency: str = "USD",
) -> dict[str, Any]:
    return {
        "observation_id": obs_id,
        "source_id": source_id,
        "reporter_entity_id": reporter,
        "partner_entity_id": partner,
        "reporter_code_native": reporter,
        "partner_code_native": partner,
        "flow_code": flow,
        "period_key": period,
        "frequency": "M",
        "product_code_native": product,
        "classification_revision": "HS2022",
        "re_export_indicator": regime,
        "canonical_usd_value": usd,
        "quality_status": status,
        "is_complete_period": is_complete,
        "currency_native": currency,
    }


def test_m01_net_balance_suppressed_for_mixed_reporters_valid_for_single() -> None:
    mixed = [
        _obs("o1", reporter="KOR", partner="CHN", flow="export", usd=10_000_000.0),
        _obs("o2", reporter="CHN", partner="KOR", flow="import", usd=12_000_000.0),
    ]
    res_mixed = compute_trade_summary(mixed, [])
    assert res_mixed["net_balance_usd"] is None
    assert res_mixed["net_balance_reason"] == "mixed_reporters_mirror_gap_not_balance"

    single = [
        _obs("o1", reporter="KOR", partner="CHN", flow="export", usd=100.0),
        _obs("o2", reporter="KOR", partner="CHN", flow="import", usd=80.0),
    ]
    res_single = compute_trade_summary(single, [])
    assert res_single["net_balance_usd"] == pytest.approx(20.0)
    assert res_single["net_balance_reason"] is None


def test_m02_resolve_disjoint_rows_excludes_world_and_inclusive_overlaps() -> None:
    rows = [
        _obs("wld", reporter="KOR", partner="WLD", flow="export", usd=500.0),
        _obs("usa", reporter="KOR", partner="USA", flow="export", usd=300.0),
        _obs("chn", reporter="KOR", partner="CHN", flow="export", usd=200.0),
        _obs("inc", reporter="HKG", partner="USA", flow="export", regime="includes_re_export", usd=900.0),
        _obs("dir", reporter="HKG", partner="USA", flow="export", regime="direct_only", usd=400.0),
        _obs("re", reporter="HKG", partner="USA", flow="re_export", regime="re_export_only", usd=500.0),
    ]
    eligible, exclusions = resolve_disjoint_rows(rows, regime_mode="direct")
    ids = {r["observation_id"] for r in eligible}
    assert ids == {"usa", "chn", "dir"}
    excluded_ids = {e["observation_id"] for e in exclusions}
    assert {"wld", "inc", "re"} <= excluded_ids

    inc_eligible, _ = resolve_disjoint_rows(rows, regime_mode="inclusive")
    inc_ids = {r["observation_id"] for r in inc_eligible}
    assert inc_ids == {"usa", "chn", "inc"}


def test_m03_calendar_small_multiples_preserves_null_gaps_and_zero_only_reporter() -> None:
    rows = [
        _obs("o1", reporter="KOR", period="2026-01", usd=100.0),
        _obs("o2", reporter="KOR", period="2026-02", usd=None, status="confidential"),
        # 2026-03 intentionally absent for KOR
        _obs("o3", reporter="SGP", period="2026-01", usd=0.0, status="observed_true_zero"),
        _obs("o4", reporter="SGP", period="2026-02", usd=0.0, status="observed_true_zero"),
    ]
    multiples = build_calendar_small_multiples(
        rows, requested_periods=["2026-01", "2026-02", "2026-03"]
    )
    by_entity = {m["entity"]: {p["period_key"]: p for p in m["series"]} for m in multiples}
    assert "KOR" in by_entity
    assert "SGP" in by_entity  # Zero-only reporter retained
    assert by_entity["KOR"]["2026-01"]["value_usd"] == pytest.approx(100.0)
    assert by_entity["KOR"]["2026-02"]["value_usd"] is None
    assert by_entity["KOR"]["2026-02"]["status"] == "confidential"
    assert by_entity["KOR"]["2026-03"]["value_usd"] is None
    assert by_entity["SGP"]["2026-01"]["value_usd"] == pytest.approx(0.0)


def test_m04_hhi_groups_by_entity_before_squaring_shares() -> None:
    rows = [
        {"entity_id": "A", "canonical_usd_value": 25.0, "quality_status": "observed_positive"},
        {"entity_id": "A", "canonical_usd_value": 25.0, "quality_status": "observed_positive"},
        {"entity_id": "B", "canonical_usd_value": 50.0, "quality_status": "observed_positive"},
    ]
    res = compute_hhi(rows, entity_key="entity_id", value_key="canonical_usd_value")
    assert res["entity_count"] == 2
    assert res["hhi_rounded"] == pytest.approx(5000.0)


def test_m05_growth_requires_complete_period_and_suppresses_duplicates() -> None:
    rows = [
        _obs("p1", period="2026-01", usd=100.0, is_complete=True),
        _obs("p2", period="2026-02", usd=120.0, is_complete=None),  # Unknown completeness
        _obs("p3", period="2026-03", usd=150.0, is_complete=True),
        _obs("p4a", period="2026-04", usd=200.0, is_complete=True),
        _obs("p4b", period="2026-04", usd=210.0, is_complete=True),  # Duplicate period
    ]
    mom = compute_mom(rows)
    by_period = {m["period_key"]: m for m in mom}
    assert by_period["2026-02"]["mom_pct"] is None
    assert by_period["2026-02"]["suppression_reason"] == "incomplete_or_unavailable"
    assert by_period["2026-04"]["mom_pct"] is None
    assert by_period["2026-04"]["suppression_reason"] == "duplicate_period"

    # Zero denominator check for YoY
    yoy_rows = [
        _obs("y1", period="2025-01", usd=0.0, status="observed_true_zero", is_complete=True),
        _obs("y2", period="2026-01", usd=50.0, status="observed_positive", is_complete=True),
    ]
    yoy = compute_yoy(yoy_rows)
    y2 = [x for x in yoy if x["period_key"] == "2026-01"][0]
    assert y2["yoy_pct"] is None
    assert y2["suppression_reason"] == "zero_denominator"


def test_m06_dual_coverage_and_ecb_eur_pivot_fx_index() -> None:
    rows = [
        _obs("c1", usd=100.0, status="observed_positive"),
        _obs("c2", usd=200.0, status="observed_positive"),
        _obs("c3", usd=0.0, status="observed_true_zero"),
        _obs("c4", usd=None, status="observed_positive"),  # Observed native, missing USD FX
        _obs("c5", usd=None, status="confidential"),
        _obs("c6", usd=None, status="missing"),
        _obs("c7", usd=None, status="unreported"),
    ]
    cov = compute_coverage_counts(rows)
    assert cov["total_rows"] == 7
    assert cov["observed_status_count"] == 4
    assert cov["usd_coverage_count"] == 3

    ecb_rates = [
        {
            "fx_source": "fx_ecb",
            "frequency": "M",
            "period_key": "2026-01",
            "rate_basis": "period_avg",
            "base_currency": "EUR",
            "currency": "USD",
            "quote_unit": "currency_per_eur",
            "rate": 1.20,
        },
        {
            "fx_source": "fx_ecb",
            "frequency": "M",
            "period_key": "2026-01",
            "rate_basis": "period_avg",
            "base_currency": "EUR",
            "currency": "HKD",
            "quote_unit": "currency_per_eur",
            "rate": 9.60,
        },
    ]
    fx_idx = _build_fx_index(ecb_rates)
    assert len(fx_idx) > 0
    # HKD->USD = (USD/EUR) / (HKD/EUR) = 1.20 / 9.60 = 0.125
    matching_vals = [v for k, v in fx_idx.items() if "HKD" in k]
    assert len(matching_vals) == 1
    assert matching_vals[0]["usd_per_native"] == pytest.approx(0.125)


def test_m07_mirror_counts_exclude_zero_vs_zero_from_trigger_denominator() -> None:
    pairs = [
        {
            "compatibility_status": "compatible",
            "partner_obs_id": "p1",
            "sym_pct_diff": 15.0,
            "exceeds_trigger": True,
        },
        {
            "compatibility_status": "compatible",
            "partner_obs_id": "p2",
            "sym_pct_diff": None,  # zero-vs-zero excluded from trigger denominator
            "exceeds_trigger": False,
        },
        {
            "compatibility_status": "unmatched",
            "partner_obs_id": "",
            "sym_pct_diff": None,
            "exceeds_trigger": False,
        },
        {
            "compatibility_status": "unmatched",
            "partner_obs_id": "",
            "sym_pct_diff": None,
            "exceeds_trigger": False,
        },
        {
            "compatibility_status": "incompatible",
            "partner_obs_id": "p5",
            "flow_compatible": False,
            "sym_pct_diff": None,
            "exceeds_trigger": False,
        },
    ]
    counts = compute_mirror_counts(pairs, trigger_threshold_pct=10.0)
    assert counts["valid_pair_count"] == 2
    assert counts["unmatched_count"] == 2
    assert counts["incompatible_count"] == 1
    assert counts["eligible_trigger_count"] == 1
    assert counts["triggers_count"] == 1
    assert counts["trigger_rate_pct"] == pytest.approx(100.0)
