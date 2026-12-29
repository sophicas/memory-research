"""Lightweight offline performance benchmarks for normalization, derived, and mirror engines."""

from __future__ import annotations

import time

from memory_intel.derived import DerivedIndicatorBuilder
from memory_intel.mirror import MirrorComparisonEngine
from memory_intel.normalization import ObservationNormalizer


def _synthetic_batch(n_pairs: int = 250) -> list[dict]:
    records: list[dict] = []
    for i in range(n_pairs):
        period = f"2026-{(i % 6) + 1:02d}"
        val = float(1_000_000 + (i * 12_345))
        records.append(
            {
                "data_label": "SYNTHETIC",
                "is_synthetic": True,
                "source_id": "synth_trade_a",
                "dataset_id": "synth_perf",
                "reporter_name_native": "Germany",
                "reporter_code_native": "DE",
                "partner_name_native": "China",
                "partner_code_native": "156",
                "flow_code": "export",
                "period_key": period,
                "frequency": "M",
                "product_code_native": "854232" if i % 2 == 0 else "847330",
                "product_desc_native": "Synthetic memory benchmark row",
                "classification_system": "HS",
                "classification_revision": "HS2022",
                "customs_regime": "general",
                "native_value": val,
                "native_currency": "EUR",
                "source_usd_value": None,
                "derived_usd_value": None,
                "quantity_1": float(100 + i),
                "quantity_1_unit": "100kg",
                "quantity_2": None,
                "valuation_basis": "fob",
                "incoterm_basis": "FOB",
                "re_export_indicator": "direct_only",
                "source_publisher": "SYNTHETIC",
                "dataset_name": "SYNTHETIC",
                "source_url": "https://example.invalid/perf",
                "retrieval_ts_utc": "2026-12-29T00:00:00Z",
                "publication_date": "2026-12-01",
                "vintage_id": "v_perf",
                "revision_status": "initial",
                "licence_status": "permitted",
                "quality_status": "observed_positive",
                "validation_flags": [],
                "is_complete_period": True,
                "notes_caveats": "[SYNTHETIC]",
            }
        )
        records.append(
            {
                "data_label": "SYNTHETIC",
                "is_synthetic": True,
                "source_id": "synth_trade_b",
                "dataset_id": "synth_perf",
                "reporter_name_native": "China",
                "reporter_code_native": "156",
                "partner_name_native": "Germany",
                "partner_code_native": "DE",
                "flow_code": "import",
                "period_key": period,
                "frequency": "M",
                "product_code_native": "854232" if i % 2 == 0 else "847330",
                "product_desc_native": "Synthetic memory benchmark row",
                "classification_system": "HS",
                "classification_revision": "HS2022",
                "customs_regime": "general",
                "native_value": val * 1.08,
                "native_currency": "USD",
                "source_usd_value": val * 1.08,
                "derived_usd_value": None,
                "quantity_1": float((100 + i) * 100),
                "quantity_1_unit": "kg",
                "quantity_2": None,
                "valuation_basis": "cif",
                "incoterm_basis": "CIF",
                "re_export_indicator": "direct_only",
                "source_publisher": "SYNTHETIC",
                "dataset_name": "SYNTHETIC",
                "source_url": "https://example.invalid/perf",
                "retrieval_ts_utc": "2026-12-29T00:00:00Z",
                "publication_date": "2026-12-01",
                "vintage_id": "v_perf",
                "revision_status": "initial",
                "licence_status": "permitted",
                "quality_status": "observed_positive",
                "validation_flags": [],
                "is_complete_period": True,
                "notes_caveats": "[SYNTHETIC]",
            }
        )
    return records


def test_offline_pipeline_performance_smoke() -> None:
    raw_rows = _synthetic_batch(n_pairs=250)  # 500 observations
    fx_rates = [
        {
            "base_currency": "EUR",
            "quote_currency": "USD",
            "period_key": f"2026-{m:02d}",
            "rate": 1.10,
            "rate_type": "monthly_avg",
            "source_id": "synth_fx",
        }
        for m in range(1, 7)
    ]

    t0 = time.perf_counter()
    normalizer = ObservationNormalizer()
    norm = normalizer.normalize_and_validate(raw_rows, is_synthetic=True, data_label="SYNTHETIC")
    t1 = time.perf_counter()
    assert not norm.invalid_records
    assert len(norm.observations) == 500

    builder = DerivedIndicatorBuilder()
    derived = builder.build_derived_rows(norm.observations, fx_rates)
    t2 = time.perf_counter()
    assert len(derived) == 500
    assert all(r["harmonised_product_id"] in {"memory_ic_unclassified", "memory_module"} for r in derived)

    derived_by_id = {r["observation_id"]: r for r in derived}
    engine = MirrorComparisonEngine()
    pairs = engine.compare(norm.observations, derived_by_obs_id=derived_by_id)
    t3 = time.perf_counter()
    assert len(pairs) > 0

    # Generous CI bounds (5s per stage) to avoid flakiness while catching regressions.
    assert (t1 - t0) < 5.0, f"Normalization too slow: {t1 - t0:.2f}s"
    assert (t2 - t1) < 5.0, f"Derived build too slow: {t2 - t1:.2f}s"
    assert (t3 - t2) < 5.0, f"Mirror comparison too slow: {t3 - t2:.2f}s"
