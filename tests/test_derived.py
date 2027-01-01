"""Tests for FX conversion, derived indicators, and strict unit-value guards."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from memory_intel.derived import (
    FORMULA_VERSION,
    DerivedIndicatorBuilder,
    compute_aggregated_unit_value,
    compute_hhi,
    compute_mom,
    compute_net_trade,
    compute_rolling,
    compute_shares,
    compute_unit_value,
    compute_yoy,
    compute_ytd,
    sym_pct_diff,
)
from memory_intel.normalization import ObservationNormalizer

FX_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_fx_rates.csv"


def _load_fx_fixture() -> list[dict]:
    with FX_FIXTURE.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r["usd_per_native"] = float(r["usd_per_native"])
        r["is_synthetic"] = r["is_synthetic"].lower() == "true"
    return rows


def _obs(**overrides):
    normalizer = ObservationNormalizer()
    rec = {
        "data_label": "SYNTHETIC",
        "is_synthetic": True,
        "source_id": "synth_trade_a",
        "dataset_id": "synth_ds_01",
        "reporter_name_native": "Republic of Korea",
        "reporter_code_native": "410",
        "partner_name_native": "China",
        "partner_code_native": "156",
        "flow_code": "export",
        "period_key": "2025-11",
        "frequency": "M",
        "product_code_native": "854232",
        "product_desc_native": "Memories",
        "classification_system": "HS",
        "classification_revision": "HS2022",
        "customs_regime": "general",
        "native_value": 1_000_000.0,
        "native_currency": "USD",
        "source_usd_value": 1_000_000.0,
        "derived_usd_value": None,
        "fx_rate_used": None,
        "fx_source": None,
        "fx_period": None,
        "quantity_1": 100.0,
        "quantity_1_unit": "kg",
        "quantity_2": None,
        "valuation_basis": "fob",
        "incoterm_basis": "FOB",
        "re_export_indicator": "direct_only",
        "source_publisher": "SYNTHETIC Publisher",
        "dataset_name": "SYNTHETIC Dataset",
        "source_url": "https://example.invalid/synth",
        "retrieval_ts_utc": "2025-12-20T00:00:00Z",
        "publication_date": "2025-12-15",
        "vintage_id": "v20251220_000000_synth",
        "revision_status": "initial",
        "licence_status": "permitted",
        "quality_status": "observed_positive",
        "validation_flags": [],
        "is_complete_period": True,
        "notes_caveats": "[SYNTHETIC]",
    }
    rec.update(overrides)
    return normalizer.normalize_record(rec, is_synthetic=True)


def test_fx_conversion_precedence_and_missing_fx_no_carry_forward() -> None:
    fx_rates = _load_fx_fixture()
    builder = DerivedIndicatorBuilder()

    # EUR 2025-11: both ECB (1.085) and BIS (1.084) exist -> ECB wins
    obs_eur = _obs(native_value=1000.0, native_currency="EUR", source_usd_value=None)
    # TWD 2025-11: BIS only (0.031)
    obs_twd = _obs(native_value=10000.0, native_currency="TWD", source_usd_value=None)
    # KRW 2025-11: only 2025-10 exists -> MUST NOT carry forward -> incompatible_currency
    obs_krw = _obs(native_value=1_000_000.0, native_currency="KRW", source_usd_value=None)
    # Source USD overrides FX
    obs_src = _obs(native_value=1000.0, native_currency="EUR", source_usd_value=1234.0)

    derived = builder.build_derived_rows([obs_eur, obs_twd, obs_krw, obs_src], fx_rates)
    d_eur, d_twd, d_krw, d_src = derived

    assert d_eur["canonical_usd_value"] == pytest.approx(1085.0)
    assert d_eur["fx_source"] == "ECB"
    assert d_eur["fx_period"] == "2025-11"
    assert d_eur["usd_value_source"] == "derived_fx"
    assert d_eur["formula_version"] == FORMULA_VERSION

    assert d_twd["canonical_usd_value"] == pytest.approx(310.0)
    assert d_twd["fx_source"] == "BIS"

    assert d_krw["canonical_usd_value"] is None
    assert d_krw["derived_usd_value"] is None
    assert d_krw["usd_value_source"] == "unavailable"
    assert d_krw["quality_status"] == "incompatible_currency"
    assert d_krw["calculation_confidence"] == "suppressed"

    assert d_src["canonical_usd_value"] == pytest.approx(1234.0)
    assert d_src["usd_value_source"] == "source_usd"
    assert d_src["fx_rate_used"] is None


def test_unit_value_strict_guards() -> None:
    ok = compute_unit_value(1000.0, 10.0, "kg")
    assert ok.unit_value_valid is True
    assert ok.implied_unit_value_usd == pytest.approx(100.0)

    # True zero USD with positive quantity is valid 0.0
    tz = compute_unit_value(0.0, 10.0, "kg")
    assert tz.unit_value_valid is True
    assert tz.implied_unit_value_usd == 0.0

    assert compute_unit_value(None, 10.0, "kg").unit_value_suppress_reason == "no_usd"
    assert compute_unit_value(1000.0, None, "kg").unit_value_suppress_reason == "qty_missing"
    assert compute_unit_value(1000.0, 0.0, "kg").unit_value_suppress_reason == "qty_non_positive"
    assert compute_unit_value(1000.0, -5.0, "kg").unit_value_suppress_reason == "qty_non_positive"
    assert compute_unit_value(1000.0, 10.0, "unknown").unit_value_suppress_reason == "incompatible_unit"
    assert compute_unit_value(1000.0, 10.0, None).unit_value_suppress_reason == "incompatible_unit"

    # Aggregated unit value must suppress mixed units (never convert kg <-> pieces)
    mixed = compute_aggregated_unit_value(
        [
            {"canonical_usd_value": 1000.0, "quantity_1": 10.0, "quantity_1_unit": "kg"},
            {"canonical_usd_value": 2000.0, "quantity_1": 20.0, "quantity_1_unit": "pieces"},
        ]
    )
    assert mixed.unit_value_valid is False
    assert mixed.implied_unit_value_usd is None
    assert mixed.unit_value_suppress_reason == "incompatible_unit"

    same_unit = compute_aggregated_unit_value(
        [
            {"canonical_usd_value": 1000.0, "quantity_1": 10.0, "quantity_1_unit": "kg"},
            {"canonical_usd_value": 3000.0, "quantity_1": 30.0, "quantity_1_unit": "kg"},
        ]
    )
    assert same_unit.unit_value_valid is True
    assert same_unit.implied_unit_value_usd == pytest.approx(100.0)


def test_net_trade_mom_yoy_ytd_and_rolling() -> None:
    assert compute_net_trade(500.0, 300.0) == pytest.approx(200.0)
    assert compute_net_trade(500.0, None) is None

    # Build 13 consecutive monthly observations (2024-11 .. 2025-11)
    series = []
    months = ["2024-11", "2024-12"] + [f"2025-{m:02d}" for m in range(1, 12)]
    for i, pk in enumerate(months):
        series.append(
            {
                "period_key": pk,
                "frequency": "M",
                "classification_revision": "HS2022",
                "quality_status": "observed_positive",
                "is_complete_period": True,
                "canonical_usd_value": 100.0 + i * 10.0,
            }
        )

    mom = compute_mom(series)
    assert mom[0]["mom_pct"] is None  # no prior month
    assert mom[1]["mom_delta_usd"] == pytest.approx(10.0)
    assert mom[1]["mom_pct"] == pytest.approx(10.0)

    yoy = compute_yoy(series)
    yoy_2025_11 = next(r for r in yoy if r["period_key"] == "2025-11")
    assert yoy_2025_11["yoy_delta_usd"] == pytest.approx(120.0)
    assert yoy_2025_11["yoy_pct"] == pytest.approx(120.0)

    ytd = compute_ytd(series, 2025, 3)
    assert ytd == pytest.approx(120.0 + 130.0 + 140.0)
    # Missing month 12 -> None
    assert compute_ytd(series, 2025, 12) is None

    roll3 = compute_rolling(series, window=3)
    assert roll3[0]["rolling_sum_usd"] is None
    assert roll3[1]["rolling_sum_usd"] is None
    assert roll3[2]["rolling_sum_usd"] == pytest.approx(100.0 + 110.0 + 120.0)

    roll12 = compute_rolling(series, window=12)
    assert roll12[10]["rolling_sum_usd"] is None
    assert roll12[11]["rolling_sum_usd"] is not None


def test_shares_hhi_and_sym_pct_diff() -> None:
    items = [
        {"entity_id": "WLD", "canonical_usd_value": 1000.0, "quality_status": "observed_positive"},
        {"entity_id": "EU_AGG", "canonical_usd_value": 500.0, "quality_status": "observed_positive"},
        {"entity_id": "CHN", "canonical_usd_value": 50.0, "quality_status": "observed_positive"},
        {"entity_id": "USA", "canonical_usd_value": 50.0, "quality_status": "observed_positive"},
    ]
    shares = compute_shares(items)
    assert shares["excluded_aggregates"] == ["EU_AGG", "WLD"]
    assert shares["total_usd"] == pytest.approx(100.0)
    assert [s["share_pct"] for s in shares["shares"]] == pytest.approx([50.0, 50.0])

    hhi = compute_hhi(items)
    assert hhi["hhi"] == pytest.approx(5000.0)
    assert hhi["hhi_rounded"] == 5000

    assert sym_pct_diff(100.0, 100.0) == pytest.approx(0.0)
    assert sym_pct_diff(0.0, 0.0) is None
    assert sym_pct_diff(10.0, 0.0) == pytest.approx(200.0)
    assert sym_pct_diff(0.0, 10.0) == pytest.approx(-200.0)
    assert sym_pct_diff(None, 10.0) is None


def test_unit_value_and_100kg_defensive_guards() -> None:
    # Direct compute_unit_value guards for non-finite and negative values
    for bad_qty in (float("nan"), float("inf"), float("-inf"), "not_a_number"):
        res = compute_unit_value(1000.0, bad_qty, "kg")  # type: ignore[arg-type]
        assert res.unit_value_valid is False
        assert res.implied_unit_value_usd is None
        assert res.unit_value_suppress_reason == "qty_invalid"

    for bad_usd in (float("nan"), float("inf"), float("-inf")):
        res = compute_unit_value(bad_usd, 10.0, "kg")
        assert res.unit_value_valid is False
        assert res.implied_unit_value_usd is None
        assert res.unit_value_suppress_reason == "value_invalid"

    neg_val = compute_unit_value(-1000.0, 10.0, "kg")
    assert neg_val.unit_value_valid is False
    assert neg_val.implied_unit_value_usd is None
    assert neg_val.unit_value_suppress_reason == "value_negative"

    # DerivedIndicatorBuilder 100kg edge cases
    builder = DerivedIndicatorBuilder()
    fx = [{"currency": "EUR", "period_key": "2025-11", "usd_per_native": 1.1, "fx_source": "ECB"}]
    base = {
        "observation_id": "p",
        "source_id": "trade_eurostat_comext",
        "period_key": "2025-11",
        "frequency": "M",
        "flow_code": "import",
        "classification_revision": "HS2022",
        "product_code_native": "854232",
        "reporter_code_native": "EU27_2020",
        "partner_code_native": "KOR",
        "native_value": 1000.0,
        "native_currency": "EUR",
        "source_usd_value": None,
        "quantity_1_unit": "100kg",
        "quality_status": "observed_positive",
    }

    r_str = builder.build_derived_rows([dict(base, quantity_1="not_a_number")], fx)[0]
    assert r_str["unit_value_valid"] is False
    assert r_str["implied_unit_value_usd"] is None
    assert r_str["unit_value_suppress_reason"] == "qty_missing"
    assert r_str["quantity_1_unit"] == "100kg"

    for bad_qty in (float("nan"), float("inf"), float("-inf")):
        r_nf = builder.build_derived_rows([dict(base, quantity_1=bad_qty)], fx)[0]
        assert r_nf["unit_value_valid"] is False
        assert r_nf["implied_unit_value_usd"] is None
        assert r_nf["unit_value_suppress_reason"] == "qty_invalid"

    r_neg = builder.build_derived_rows([dict(base, quantity_1=10.0, native_value=-1000.0)], fx)[0]
    assert r_neg["unit_value_valid"] is False
    assert r_neg["implied_unit_value_usd"] is None
    assert r_neg["unit_value_suppress_reason"] == "value_negative"

    # Valid numeric string quantity still converts 100kg -> kg properly
    r_ok = builder.build_derived_rows([dict(base, quantity_1="12.5")], fx)[0]
    assert r_ok["unit_value_valid"] is True
    assert r_ok["quantity_1_unit"] == "kg"
    assert r_ok["implied_unit_value_usd"] == pytest.approx(0.88)



@pytest.mark.parametrize("bad", [True, "bad", float("nan"), float("inf"), float("-inf"), -1, 10**500])
@pytest.mark.parametrize("field", ["source_usd_value", "native_value"])
def test_trade_amount_suppressed_before_aggregation(field, bad):
    obs = {"quality_status": "observed_positive", "native_currency": "USD", "native_value": 100,
           "quantity_1": 2, "quantity_1_unit": "kg", field: bad}
    row, = DerivedIndicatorBuilder().build_derived_rows([obs])
    assert row["canonical_usd_value"] is None and row["derived_usd_value"] is None
    assert row["usd_value_source"] == "unavailable"
    assert row["quality_status"] == "missing" and row["calculation_confidence"] == "suppressed"
    assert row["unit_value_suppress_reason"] == ("value_negative" if bad == -1 else "value_invalid")


@pytest.mark.parametrize("bad", [False, "bad", float("nan"), float("inf"), -2, 10**500])
def test_aggregate_uses_single_observation_guards(bad):
    good = dict(canonical_usd_value=10, quantity_1=2, quantity_1_unit="kg")
    for key in good:
        invalid = {**good, key: bad}
        result = compute_aggregated_unit_value([good, invalid])
        assert not result.unit_value_valid
        assert result == compute_unit_value(**invalid)


def test_overflow_and_real_zero_remain_distinct():
    obs = dict(quality_status="observed_positive", native_currency="EUR", native_value=1e308,
               period_key="2025-01", quantity_1=2, quantity_1_unit="kg")
    fx = dict(currency="EUR", period_key="2025-01", usd_per_native=2, fx_source="ECB")
    builder = DerivedIndicatorBuilder()
    row, = builder.build_derived_rows([obs], [fx])
    assert row["canonical_usd_value"] is None and row["unit_value_suppress_reason"] == "value_invalid"
    missing, = builder.build_derived_rows([obs], [dict(fx, usd_per_native=float("nan"))])
    assert missing["quality_status"] == "incompatible_currency"
    zero, = builder.build_derived_rows([dict(obs, source_usd_value=0, quality_status="observed_zero")])
    assert zero["canonical_usd_value"] == 0 and zero["unit_value_valid"]
    huge = dict(canonical_usd_value=1e308, quantity_1=1, quantity_1_unit="kg")
    assert not compute_aggregated_unit_value([huge, huge]).unit_value_valid
    large_qty = dict(huge, canonical_usd_value=1, quantity_1=1e308)
    assert not compute_aggregated_unit_value([large_qty, large_qty]).unit_value_valid
