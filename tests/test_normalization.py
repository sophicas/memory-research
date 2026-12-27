"""Tests for ObservationNormalizer (36 contractual fields, 17 statuses, schema validation)."""

from __future__ import annotations

import json
from pathlib import Path

from memory_intel.core.constants import (
    CONTRACTUAL_OBSERVATION_FIELDS,
    OBSERVATION_STATUS_VALUES,
)
from memory_intel.normalization import ObservationNormalizer

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "synthetic_trade_observations.json"


def _base_raw(**overrides):
    rec = {
        "data_label": "SYNTHETIC",
        "is_synthetic": True,
        "source_id": "synth_trade_a",
        "dataset_id": "synth_ds_01",
        "reporter_name_native": "Republic of Korea",
        "reporter_code_native": "0410",
        "partner_name_native": "China",
        "partner_code_native": "156",
        "flow_code": "EXP",
        "period_key": "2025-11",
        "frequency": "m",
        "product_code_native": "0854232",
        "product_desc_native": "Electronic integrated circuits: memories",
        "classification_system": "HS",
        "classification_revision": "HS2022",
        "customs_regime": "general",
        "native_value": 1000000,
        "native_currency": "usd",
        "source_usd_value": 1000000,
        "derived_usd_value": None,
        "fx_rate_used": None,
        "fx_source": None,
        "fx_period": None,
        "quantity_1": 500,
        "quantity_1_unit": "kgs",
        "quantity_2": None,
        "quantity_2_unit": None,
        "valuation_basis": "fob",
        "incoterm_basis": "fob",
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
        "validation_flags": ["VR-18", "VR-18"],
        "notes_caveats": "Unit test row",
    }
    rec.update(overrides)
    return rec


def test_normalizer_preserves_all_36_contractual_fields_and_leading_zeros() -> None:
    normalizer = ObservationNormalizer()
    obs = normalizer.normalize_record(_base_raw(), is_synthetic=True)

    for field_name in CONTRACTUAL_OBSERVATION_FIELDS:
        assert field_name in obs, f"Missing contractual field: {field_name}"

    assert obs["reporter_code_native"] == "0410"
    assert obs["product_code_native"] == "0854232"
    assert obs["flow_code"] == "export"
    assert obs["frequency"] == "M"
    assert obs["native_currency"] == "USD"
    assert obs["quantity_1_unit"] == "kg"
    assert obs["incoterm_basis"] == "FOB"
    assert obs["validation_flags"] == ["VR-18"]
    assert "[SYNTHETIC]" in obs["notes_caveats"]
    assert len(obs["record_hash"]) == 64
    assert obs["observation_id"].startswith("obs_")
    assert normalizer.validate_schema(obs) == []


def test_normalizer_preserves_all_17_canonical_status_states() -> None:
    normalizer = ObservationNormalizer()
    assert len(OBSERVATION_STATUS_VALUES) == 17

    for status in OBSERVATION_STATUS_VALUES:
        is_zero = status == "observed_true_zero"
        is_pos = status == "observed_positive"
        val = 0.0 if is_zero else (1000.0 if is_pos else None)
        obs = normalizer.normalize_record(
            _base_raw(native_value=val, source_usd_value=val, quality_status=status),
            is_synthetic=True,
        )
        assert obs["quality_status"] == status
        assert normalizer.validate_schema(obs) == []


def test_normalizer_never_coerces_null_or_sentinels_to_zero() -> None:
    normalizer = ObservationNormalizer()
    for sentinel in (None, "", "NA", "n/a", "-", "..", "C", "S"):
        obs = normalizer.normalize_record(
            _base_raw(native_value=sentinel, source_usd_value=sentinel, quality_status=None),
            is_synthetic=True,
        )
        assert obs["native_value"] is None
        assert obs["source_usd_value"] is None
        assert obs["quality_status"] == "missing"

    # Explicit numeric zero becomes observed_true_zero
    zero_obs = normalizer.normalize_record(
        _base_raw(native_value=0, source_usd_value=0, quality_status=None),
        is_synthetic=True,
    )
    assert zero_obs["native_value"] == 0.0
    assert zero_obs["quality_status"] == "observed_true_zero"


def test_synthetic_fixture_normalizes_and_validates_against_schema() -> None:
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert payload["is_synthetic"] is True
    assert payload["data_label"] == "SYNTHETIC"

    normalizer = ObservationNormalizer()
    batch = normalizer.normalize_and_validate(
        payload["observations"],
        is_synthetic=True,
        data_label="SYNTHETIC",
    )
    assert batch.is_synthetic is True
    assert batch.data_label == "SYNTHETIC"
    assert batch.schema_errors == []
    assert len(batch.observations) == len(payload["observations"])


def test_invalid_record_is_not_silently_dropped() -> None:
    normalizer = ObservationNormalizer()
    bad = _base_raw(quality_status="invented_status", flow_code="export")
    batch = normalizer.normalize_and_validate([bad], is_synthetic=True)
    assert len(batch.observations) == 0
    assert len(batch.invalid_records) == 1
    assert len(batch.schema_errors) >= 1
    assert any("quality_status" in err.path for err in batch.schema_errors)
