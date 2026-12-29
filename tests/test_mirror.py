"""Tests for strict 8-key MirrorComparisonEngine (FOB/CIF separation, no silent reconciliation)."""

from __future__ import annotations

import pytest

from memory_intel.mirror import MirrorComparisonEngine, MirrorEngineConfig
from memory_intel.normalization import ObservationNormalizer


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
        "native_value": 10_000_000.0,
        "native_currency": "USD",
        "source_usd_value": 10_000_000.0,
        "derived_usd_value": None,
        "fx_rate_used": None,
        "fx_source": None,
        "fx_period": None,
        "quantity_1": 500.0,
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


def test_strict_8_key_valid_pair_preserves_fob_cif_and_no_reconciliation() -> None:
    exp = _obs(
        source_id="src_kor", reporter_code_native="410", partner_code_native="156",
        flow_code="export", incoterm_basis="FOB", valuation_basis="fob",
        source_usd_value=10_000_000.0, native_value=10_000_000.0,
    )
    imp = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="CIF", valuation_basis="cif",
        source_usd_value=12_000_000.0, native_value=12_000_000.0,
    )

    engine = MirrorComparisonEngine(MirrorEngineConfig(discrepancy_threshold_pct=10.0))
    pairs = engine.compare([exp, imp])
    assert len(pairs) == 1
    p = pairs[0]

    assert p["compatibility_status"] == "valid_pair"
    assert p["direction_reversed"] is True
    assert p["flow_compatible"] is True
    assert p["quantity_basis_compatible"] is True
    assert p["unit_compatible"] is True
    assert p["reporter_basis"] == "FOB"
    assert p["partner_basis"] == "CIF"
    # Values are NEVER adjusted or reconciled
    assert p["reporter_value_usd"] == pytest.approx(10_000_000.0)
    assert p["partner_value_usd"] == pytest.approx(12_000_000.0)
    assert p["abs_diff_usd"] == pytest.approx(-2_000_000.0)
    # 200 * (10 - 12) / (10 + 12) = -18.1818...
    assert p["sym_pct_diff"] == pytest.approx(200.0 * -2.0 / 22.0)
    assert p["exceeds_trigger"] is True
    assert p["freight_insurance_note"] is not None
    assert "Informational only" in p["freight_insurance_note"]


def test_mirror_rejects_mismatched_keys() -> None:
    engine = MirrorComparisonEngine()
    base_exp = _obs(
        source_id="src_kor", reporter_code_native="410", partner_code_native="156",
        flow_code="export", incoterm_basis="FOB",
    )

    # Unit mismatch (kg vs pieces)
    imp_unit = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="CIF", quantity_1_unit="pieces",
    )
    res_unit = engine.compare([base_exp, imp_unit])
    assert res_unit[0]["compatibility_status"] == "incompatible_unit"
    assert res_unit[0]["unit_compatible"] is False
    assert res_unit[0]["sym_pct_diff"] is None

    # Classification revision mismatch (HS2022 vs HS2017)
    imp_rev = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="CIF", classification_revision="HS2017",
    )
    res_rev = engine.compare([base_exp, imp_rev])
    assert res_rev[0]["compatibility_status"] == "incompatible_classification"

    # Product mismatch (854232 vs 852351)
    imp_prod = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="CIF", product_code_native="852351",
    )
    res_prod = engine.compare([base_exp, imp_prod])
    assert res_prod[0]["compatibility_status"] == "incompatible_product"

    # Quantity basis mismatch (one side reports qty, other omits)
    imp_no_qty = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="CIF", quantity_1=None, quantity_1_unit=None,
    )
    res_qty = engine.compare([base_exp, imp_no_qty])
    assert res_qty[0]["compatibility_status"] == "incompatible_quantity_basis"


def test_mirror_surfaces_unmatched_and_historical_deviation() -> None:
    exp_only = _obs(
        source_id="src_kor", reporter_code_native="410", partner_code_native="842",
        partner_name_native="United States", flow_code="export",
    )
    engine = MirrorComparisonEngine()
    unmatched = engine.compare([exp_only])
    assert len(unmatched) == 1
    assert unmatched[0]["compatibility_status"] == "unmatched"
    assert unmatched[0]["partner_obs_id"] is None

    # Historical deviation calculation
    exp = _obs(
        source_id="src_kor", reporter_code_native="410", partner_code_native="156",
        flow_code="export", source_usd_value=10_000_000.0, native_value=10_000_000.0,
    )
    imp = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="CIF",
        source_usd_value=12_000_000.0, native_value=12_000_000.0,
    )
    history = [
        {
            "reporter_entity_id": "KOR",
            "partner_entity_id": "CHN",
            "product_equivalence_key": "HS2022:854232",
            "compatibility_status": "valid_pair",
            "sym_pct_diff": -5.0,
        },
        {
            "reporter_entity_id": "KOR",
            "partner_entity_id": "CHN",
            "product_equivalence_key": "HS2022:854232",
            "compatibility_status": "valid_pair",
            "sym_pct_diff": -7.0,
        },
    ]
    pairs = engine.compare([exp, imp], historical_pairs=history)
    expected_spd = 200.0 * (10.0 - 12.0) / 22.0
    assert pairs[0]["historical_deviation"] == pytest.approx(expected_spd - (-6.0))


def test_mirror_zero_denominator_and_true_zero_values() -> None:
    exp_zero = _obs(
        source_id="src_kor", reporter_code_native="410", partner_code_native="156",
        flow_code="export", incoterm_basis="FOB", valuation_basis="fob",
        quality_status="observed_true_zero",
        source_usd_value=0.0, native_value=0.0, quantity_1=0.0,
    )
    imp_zero = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="CIF", valuation_basis="cif",
        quality_status="observed_true_zero",
        source_usd_value=0.0, native_value=0.0, quantity_1=0.0,
    )
    engine = MirrorComparisonEngine()
    pairs = engine.compare([exp_zero, imp_zero])
    assert len(pairs) == 1
    p = pairs[0]
    # Zero denominator must never raise ZeroDivisionError or produce NaN/inf.
    assert p["sym_pct_diff"] is None
    assert p["exceeds_trigger"] is False


def test_mirror_missing_partner_code_remains_unmatched() -> None:
    exp_missing_partner = _obs(
        source_id="src_kor", reporter_code_native="410",
        partner_code_native="UNKNOWN", partner_name_native="Unknown",
        flow_code="export", incoterm_basis="FOB", valuation_basis="fob",
        source_usd_value=5_000_000.0, native_value=5_000_000.0,
    )
    imp_valid = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="CIF", valuation_basis="cif",
        source_usd_value=5_100_000.0, native_value=5_100_000.0,
    )
    engine = MirrorComparisonEngine()
    pairs = engine.compare([exp_missing_partner, imp_valid])
    assert len(pairs) == 2
    assert all(p["compatibility_status"] == "unmatched" for p in pairs)
    # Each unmatched row has exactly one missing side (never silently paired).
    assert all((p["reporter_obs_id"] is None) != (p["partner_obs_id"] is None) for p in pairs)


def test_mirror_fob_cif_same_basis_and_unit_case_insensitivity() -> None:
    exp = _obs(
        source_id="src_kor", reporter_code_native="410", partner_code_native="156",
        flow_code="export", incoterm_basis="FOB", valuation_basis="fob",
        quantity_1_unit="KG",
        source_usd_value=10_000_000.0, native_value=10_000_000.0,
    )
    imp_same_basis = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", incoterm_basis="FOB", valuation_basis="fob",
        quantity_1_unit="kg",
        source_usd_value=10_500_000.0, native_value=10_500_000.0,
    )
    engine = MirrorComparisonEngine(MirrorEngineConfig(discrepancy_threshold_pct=10.0))
    pairs = engine.compare([exp, imp_same_basis])
    assert len(pairs) == 1
    p = pairs[0]
    assert p["compatibility_status"] == "valid_pair"
    assert p["reporter_basis"] == "FOB"
    assert p["partner_basis"] == "FOB"
    assert p["unit_compatible"] is True
    assert p["exceeds_trigger"] is False


def test_mirror_incompatible_classification_revision_and_unit_both_rejected() -> None:
    exp = _obs(
        source_id="src_kor", reporter_code_native="410", partner_code_native="156",
        flow_code="export", classification_system="HS", classification_revision="HS2022",
        quantity_1_unit="kg",
    )
    imp_rev = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", classification_system="HS", classification_revision="HS2017",
        quantity_1_unit="kg",
    )
    imp_unit = _obs(
        source_id="src_chn", reporter_code_native="156", partner_code_native="410",
        reporter_name_native="China", partner_name_native="Republic of Korea",
        flow_code="import", classification_system="HS", classification_revision="HS2022",
        quantity_1_unit="units",
    )
    engine = MirrorComparisonEngine()
    res_rev = engine.compare([exp, imp_rev])
    assert res_rev[0]["compatibility_status"] == "incompatible_classification"
    assert res_rev[0]["sym_pct_diff"] is None

    res_unit = engine.compare([exp, imp_unit])
    assert res_unit[0]["compatibility_status"] == "incompatible_unit"
    assert res_unit[0]["sym_pct_diff"] is None

