"""Tests for ALL 21 validation rules (VR-01..VR-21) and QuarantineQueue."""

from __future__ import annotations

from datetime import date

import pytest

from memory_intel.derived import DerivedIndicatorBuilder
from memory_intel.normalization import ObservationNormalizer
from memory_intel.storage import DuckDBStorageBackend
from memory_intel.validation import (
    QuarantineQueue,
    ValidationEngine,
    ValidationIssue,
    ValidationThresholds,
    check_stale_lag,
)

REF_DATE = date(2025, 12, 20)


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


def _engine() -> ValidationEngine:
    return ValidationEngine(
        thresholds=ValidationThresholds.from_app_config(),
        reference_date=REF_DATE,
    )


def test_clean_observation_triggers_zero_rules() -> None:
    res = _engine().validate_batch([_obs()])
    assert res.issues == []
    assert len(res.quarantine_queue) == 0


def test_vr01_required_identifiers() -> None:
    bad = _obs(dataset_name="")
    res = _engine().validate_batch([bad])
    assert "VR-01" in res.rules_triggered
    assert len(res.quarantine_queue) >= 1


def test_vr02_period_format_and_future_date() -> None:
    assert "VR-02" not in _engine().validate_batch([_obs(period_key="2025-11")]).rules_triggered
    assert "VR-02" in _engine().validate_batch([_obs(period_key="2025-13")]).rules_triggered
    assert "VR-02" in _engine().validate_batch([_obs(period_key="2026-01")]).rules_triggered


def test_vr03_frequency_mismatch() -> None:
    assert "VR-03" not in _engine().validate_batch([_obs(frequency="M", period_key="2025-11")]).rules_triggered
    assert "VR-03" in _engine().validate_batch([_obs(frequency="A", period_key="2025-11")]).rules_triggered
    assert "VR-03" in _engine().validate_batch([_obs(frequency="X", period_key="2025-11")]).rules_triggered


def test_vr04_duplicate_keys() -> None:
    r1 = _obs()
    r2 = _obs()
    res = _engine().validate_batch([r1, r2])
    assert "VR-04" in res.rules_triggered
    assert len(res.quarantine_queue) >= 2


def test_vr05_reporter_code() -> None:
    assert "VR-05" not in _engine().validate_batch([_obs(reporter_code_native="410")]).rules_triggered
    assert (
        "VR-05"
        in _engine().validate_batch(
            [_obs(reporter_code_native="9999", reporter_name_native="Unknownland")]
        ).rules_triggered
    )


def test_vr06_partner_code_including_special_entities() -> None:
    for code, name in [("0", "World"), ("899", "Areas, nes"), ("CONF", "Confidential"), ("344", "Hong Kong SAR")]:
        assert (
            "VR-06"
            not in _engine().validate_batch([_obs(partner_code_native=code, partner_name_native=name)]).rules_triggered
        )
    assert (
        "VR-06"
        in _engine().validate_batch(
            [_obs(partner_code_native="9999", partner_name_native="Ghost Partner")]
        ).rules_triggered
    )


def test_vr07_product_code_and_ssd_separation() -> None:
    assert "VR-07" not in _engine().validate_batch([_obs(product_code_native="854232")]).rules_triggered
    assert "VR-07" in _engine().validate_batch([_obs(product_code_native="999999")]).rules_triggered

    # Trigger SSD 852351 mistakenly mapped to memory_ic_unclassified
    ssd = _obs(product_code_native="852351")
    res = _engine().validate_batch(
        [ssd], derived_by_obs_id={ssd["observation_id"]: {"harmonised_product_id": "memory_ic_unclassified"}}
    )
    assert "VR-07" in res.rules_triggered


def test_vr08_classification_version_and_break() -> None:
    assert "VR-08" not in _engine().validate_batch([_obs(period_key="2025-11", classification_revision="HS2022")]).rules_triggered
    assert "VR-08" in _engine().validate_batch([_obs(period_key="2021-11", classification_revision="HS2022")]).rules_triggered
    assert "VR-08" in _engine().validate_batch([_obs(classification_revision="unknown")]).rules_triggered


def test_vr09_flow_and_re_export_regime() -> None:
    assert "VR-09" not in _engine().validate_batch([_obs(flow_code="export", re_export_indicator="direct_only")]).rules_triggered
    assert "VR-09" in _engine().validate_batch([_obs(flow_code="bad_flow")]).rules_triggered
    assert "VR-09" in _engine().validate_batch([_obs(flow_code="export", re_export_indicator="includes_re_export")]).rules_triggered


def test_vr10_currency_and_missing_fx() -> None:
    bad_ccy = _obs(native_value=100.0, native_currency="INVALID", source_usd_value=None)
    assert "VR-10" in _engine().validate_batch([bad_ccy]).rules_triggered

    missing_fx_obs = _obs(native_value=1000.0, native_currency="KRW", source_usd_value=None)
    derived = DerivedIndicatorBuilder().build_derived_rows([missing_fx_obs], [])
    assert derived[0]["quality_status"] == "incompatible_currency"
    res = _engine().validate_batch(
        [missing_fx_obs], derived_by_obs_id={missing_fx_obs["observation_id"]: derived[0]}
    )
    assert "VR-10" in res.rules_triggered


def test_vr11_quantity_unit_and_series_unit_change() -> None:
    assert "VR-11" in _engine().validate_batch([_obs(quantity_1=10.0, quantity_1_unit="unknown")]).rules_triggered
    assert "VR-11" in _engine().validate_batch([_obs(quantity_1=0.0, quantity_1_unit="kg")]).rules_triggered

    # Unit switch across periods in same series
    m1 = _obs(period_key="2025-10", quantity_1=10.0, quantity_1_unit="kg")
    m2 = _obs(period_key="2025-11", quantity_1=200.0, quantity_1_unit="pieces")
    assert "VR-11" in _engine().validate_batch([m1, m2]).rules_triggered


def test_vr12_valuation_basis() -> None:
    assert "VR-12" not in _engine().validate_batch([_obs(valuation_basis="fob", incoterm_basis="FOB")]).rules_triggered
    assert "VR-12" in _engine().validate_batch([_obs(valuation_basis="unknown", incoterm_basis="unknown")]).rules_triggered
    assert "VR-12" in _engine().validate_batch([_obs(incoterm_basis="mixed")]).rules_triggered


def test_vr13_missingness_semantics() -> None:
    clean_missing = _obs(native_value=None, source_usd_value=None, quality_status="missing")
    assert "VR-13" not in _engine().validate_batch([clean_missing]).rules_triggered
    bad_missing = _obs(native_value=0.0, source_usd_value=0.0, quality_status="missing")
    assert "VR-13" in _engine().validate_batch([bad_missing]).rules_triggered


def test_vr14_true_zero_and_sudden_drop() -> None:
    clean_tz = _obs(native_value=0.0, source_usd_value=0.0, quality_status="observed_true_zero", quantity_1=None, quantity_1_unit=None)
    assert "VR-14" not in _engine().validate_batch([clean_tz]).rules_triggered

    # Sudden drop to zero on >= $1M series
    prev = _obs(period_key="2025-10", source_usd_value=2_000_000.0, native_value=2_000_000.0)
    curr = _obs(period_key="2025-11", source_usd_value=0.0, native_value=0.0, quality_status="observed_true_zero", quantity_1=None, quantity_1_unit=None)
    assert "VR-14" in _engine().validate_batch([prev, curr]).rules_triggered


def test_vr15_extreme_mom_and_yoy_thresholds() -> None:
    # MoM >= 50% on >= $1M triggers quarantine
    m1 = _obs(period_key="2025-10", source_usd_value=1_000_000.0, native_value=1_000_000.0)
    m2 = _obs(period_key="2025-11", source_usd_value=1_600_000.0, native_value=1_600_000.0)
    res_mom = _engine().validate_batch([m1, m2])
    assert "VR-15" in res_mom.rules_triggered
    assert len(res_mom.quarantine_queue) >= 1

    # Below $1M should NOT trigger
    s1 = _obs(period_key="2025-10", source_usd_value=100_000.0, native_value=100_000.0)
    s2 = _obs(period_key="2025-11", source_usd_value=500_000.0, native_value=500_000.0)
    assert "VR-15" not in _engine().validate_batch([s1, s2]).rules_triggered

    # YoY >= 100% on >= $1M triggers quarantine
    y1 = _obs(period_key="2024-11", source_usd_value=1_000_000.0, native_value=1_000_000.0)
    y2 = _obs(period_key="2025-11", source_usd_value=2_100_000.0, native_value=2_100_000.0)
    assert "VR-15" in _engine().validate_batch([y1, y2]).rules_triggered


def test_vr16_revisions_against_prior_vintage() -> None:
    prior = _obs(vintage_id="v1", source_usd_value=1_000_000.0, native_value=1_000_000.0)
    same = _obs(vintage_id="v2", source_usd_value=1_000_000.0, native_value=1_000_000.0)
    revised = _obs(vintage_id="v2", source_usd_value=1_250_000.0, native_value=1_250_000.0)

    assert "VR-16" not in _engine().validate_batch([same], prior_observations=[prior]).rules_triggered
    assert "VR-16" in _engine().validate_batch([revised], prior_observations=[prior]).rules_triggered


def test_vr17_annual_vs_complete_12_months() -> None:
    months = [
        _obs(period_key=f"2024-{m:02d}", source_usd_value=100_000.0, native_value=100_000.0)
        for m in range(1, 13)
    ]
    ann_ok = _obs(period_key="2024", frequency="A", source_usd_value=1_210_000.0, native_value=1_210_000.0)
    ann_bad = _obs(period_key="2024", frequency="A", source_usd_value=1_300_000.0, native_value=1_300_000.0)

    assert "VR-17" not in _engine().validate_batch([*months, ann_ok]).rules_triggered
    assert "VR-17" in _engine().validate_batch([*months, ann_bad]).rules_triggered

    # Partial year (only 11 months) must NOT trigger VR-17
    assert "VR-17" not in _engine().validate_batch([*months[:11], ann_bad]).rules_triggered


def test_vr18_mirror_discrepancy() -> None:
    exp_obs = _obs(
        source_id="src_a", reporter_code_native="410", partner_code_native="156",
        flow_code="export", incoterm_basis="FOB", valuation_basis="fob",
        source_usd_value=10_000_000.0, native_value=10_000_000.0,
    )
    imp_ok = _obs(
        source_id="src_b", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="CIF", valuation_basis="cif",
        source_usd_value=10_500_000.0, native_value=10_500_000.0,
    )
    imp_bad = _obs(
        source_id="src_b", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="CIF", valuation_basis="cif",
        source_usd_value=12_000_000.0, native_value=12_000_000.0,
    )
    assert "VR-18" not in _engine().validate_batch([exp_obs, imp_ok]).rules_triggered
    assert "VR-18" in _engine().validate_batch([exp_obs, imp_bad]).rules_triggered


def test_vr19_cross_source_divergence() -> None:
    a = _obs(source_id="src_a", source_usd_value=1_000_000.0, native_value=1_000_000.0)
    b_ok = _obs(source_id="src_b", source_usd_value=1_010_000.0, native_value=1_010_000.0)
    b_bad = _obs(source_id="src_b", source_usd_value=1_200_000.0, native_value=1_200_000.0)
    assert "VR-19" not in _engine().validate_batch([a, b_ok]).rules_triggered
    assert "VR-19" in _engine().validate_batch([a, b_bad]).rules_triggered


def test_vr20_country_code_and_boundary_changes() -> None:
    # Historical structural break entity EU_28
    eu28 = _obs(reporter_code_native="EU_28", reporter_name_native="EU-28")
    assert "VR-20" in _engine().validate_batch([eu28]).rules_triggered

    # Name change for same code between vintages
    prior = _obs(vintage_id="v1", reporter_code_native="410", reporter_name_native="Republic of Korea")
    curr = _obs(vintage_id="v2", reporter_code_native="410", reporter_name_native="South Korea Renamed")
    assert "VR-20" in _engine().validate_batch([curr], prior_observations=[prior]).rules_triggered


def test_vr21_product_code_changes_between_vintages() -> None:
    prior = _obs(vintage_id="v1", product_code_native="854232")
    added = _obs(vintage_id="v2", product_code_native="852351")
    res = _engine().validate_batch([prior, added], prior_observations=[prior])
    assert "VR-21" in res.rules_triggered


def test_stale_lag_grace_days_15() -> None:
    assert check_stale_lag("2025-11-20", expected_lag_days=30, reference_date=REF_DATE, grace_days=15) is False
    assert check_stale_lag("2025-11-01", expected_lag_days=30, reference_date=REF_DATE, grace_days=15) is True


def test_quarantine_queue_resolution_and_persistence() -> None:
    q = QuarantineQueue()
    issue = ValidationIssue(
        rule_id="VR-15",
        severity="quarantine",
        message="Extreme MoM",
        source_id="synth_trade_a",
        observation_id="obs_123",
    )
    entry = q.enqueue(issue)
    assert entry.resolution_status == "open"
    assert "obs_123" in q.open_observation_ids()

    with pytest.raises(ValueError, match="justification"):
        q.resolve(entry.issue_id, "overridden", reviewer="maintainer", justification="")

    q.resolve(
        entry.issue_id,
        "overridden",
        reviewer="maintainer",
        justification="Confirmed spike in synthetic fixture test",
    )
    assert entry.resolution_status == "overridden"
    assert "obs_123" not in q.open_observation_ids()

    with DuckDBStorageBackend(":memory:") as db:
        assert q.save_to_storage(db) == 1
        rows = db.read_table("quarantine_queue")
        assert len(rows) == 1
        assert rows[0]["resolution_status"] == "overridden"
