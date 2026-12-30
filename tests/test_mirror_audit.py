"""Offline unit tests for mirror-gap reconciliation audit report and CLI command."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.cli import build_parser

from memory_intel.reporting.mirror_audit import (
    build_mirror_audit_report,
    render_mirror_audit_markdown,
)


def _sample_mirror_rows() -> list[dict]:
    return [
        # Large FOB vs CIF discrepancy (>= 10%)
        {
            "period_key": "2026-09",
            "product_equivalence_key": "HS2022:854232",
            "reporter_entity_id": "DEU",
            "partner_entity_id": "SGP",
            "reporter_obs_id": "o1",
            "partner_obs_id": "o2",
            "reporter_basis": "FOB",
            "partner_basis": "CIF",
            "reporter_value_usd": 100_000_000.0,
            "partner_value_usd": 130_000_000.0,
            "abs_diff_usd": -30_000_000.0,
            "sym_pct_diff": -26.0869565,
            "compatibility_status": "valid_pair",
            "freight_insurance_note": "Informational only",
            "caveats": "Unadjusted FOB vs CIF",
        },
        # Same-basis CIF vs CIF small discrepancy (< 10%, should NOT appear in top_discrepancies)
        {
            "period_key": "2026-09",
            "product_equivalence_key": "HS2022:854232",
            "reporter_entity_id": "FRA",
            "partner_entity_id": "NLD",
            "reporter_obs_id": "o3",
            "partner_obs_id": "o4",
            "reporter_basis": "CIF",
            "partner_basis": "CIF",
            "reporter_value_usd": 50_000_000.0,
            "partner_value_usd": 52_000_000.0,
            "abs_diff_usd": -2_000_000.0,
            "sym_pct_diff": -3.9215686,
            "compatibility_status": "valid_pair",
            "freight_insurance_note": None,
            "caveats": None,
        },
        # Unmatched export in 2026-08 + unmatched import in 2026-09 => 1-month lag hint
        {
            "period_key": "2026-08",
            "product_equivalence_key": "HS2022:852351",
            "reporter_entity_id": "SGP",
            "partner_entity_id": "DEU",
            "reporter_obs_id": "o5",
            "partner_obs_id": None,
            "reporter_basis": "FOB",
            "partner_basis": "unknown",
            "reporter_value_usd": 12_000_000.0,
            "partner_value_usd": None,
            "abs_diff_usd": None,
            "sym_pct_diff": None,
            "compatibility_status": "unmatched",
        },
        {
            "period_key": "2026-09",
            "product_equivalence_key": "HS2022:852351",
            "reporter_entity_id": "SGP",
            "partner_entity_id": "DEU",
            "reporter_obs_id": None,
            "partner_obs_id": "o6",
            "reporter_basis": "unknown",
            "partner_basis": "CIF",
            "reporter_value_usd": None,
            "partner_value_usd": 12_400_000.0,
            "abs_diff_usd": None,
            "sym_pct_diff": None,
            "compatibility_status": "unmatched",
        },
        # Incompatible unit pair
        {
            "period_key": "2026-09",
            "product_equivalence_key": "HS2022:854232",
            "reporter_entity_id": "HKG",
            "partner_entity_id": "DEU",
            "reporter_obs_id": "o7",
            "partner_obs_id": "o8",
            "reporter_basis": "FOB",
            "partner_basis": "CIF",
            "reporter_value_usd": 5_000_000.0,
            "partner_value_usd": 5_100_000.0,
            "abs_diff_usd": None,
            "sym_pct_diff": None,
            "compatibility_status": "incompatible_unit",
        },
    ]


def test_mirror_audit_keeps_bases_separate_flags_discrepancies_and_detects_lag() -> None:
    report = build_mirror_audit_report(
        _sample_mirror_rows(),
        snapshot_id="snap_test_001",
        discrepancy_threshold_pct=10.0,
        top_n=10,
    )
    assert report["snapshot_id"] == "snap_test_001"
    s = report["summary"]
    assert s["total_rows"] == 5
    assert s["valid_pairs"] == 2
    assert s["discrepancy_count"] == 1
    assert s["unmatched_total"] == 2
    assert s["unmatched_export_only"] == 1
    assert s["unmatched_import_only"] == 1
    assert s["incompatible_pairs"] == 1

    # FOB vs CIF and CIF vs CIF must remain strictly separate buckets.
    splits = {b["basis_pair"]: b for b in report["valuation_basis_splits"]}
    assert "FOB vs CIF" in splits
    assert "CIF vs CIF" in splits
    assert splits["FOB vs CIF"]["exporter_sum_usd"] == 100_000_000.0
    assert splits["FOB vs CIF"]["importer_sum_usd"] == 130_000_000.0
    assert splits["FOB vs CIF"]["discrepancy_count"] == 1
    assert splits["CIF vs CIF"]["discrepancy_count"] == 0

    # Top discrepancy is DEU -> SGP only.
    assert len(report["top_discrepancies"]) == 1
    assert report["top_discrepancies"][0]["corridor"] == "DEU -> SGP"

    # 1-month lag hint detected for SGP -> DEU (2026-08 export vs 2026-09 import).
    assert len(report["one_month_lag_hints"]) == 1
    lag = report["one_month_lag_hints"][0]
    assert lag["corridor"] == "SGP -> DEU"
    assert lag["lag_months"] == 1
    assert lag["export_period"] == "2026-08"
    assert lag["import_period"] == "2026-09"

    md = render_mirror_audit_markdown(report)
    assert "# Mirror-Gap Reconciliation Audit Report" in md
    assert "DEU -> SGP" in md
    assert "FOB vs CIF" in md
    assert "lag `+1` mo" in md


def test_mirror_audit_cli_subcommand_writes_markdown_and_json(tmp_path: Path) -> None:
    parser = build_parser()
    out_md = tmp_path / "audit.md"
    args = parser.parse_args(
        [
            "mirror-audit",
            "--data-dir",
            str(tmp_path / "empty_data"),
            "--format",
            "markdown",
            "--output",
            str(out_md),
        ]
    )
    assert args.func(args) == 0
    text = out_md.read_text(encoding="utf-8")
    assert "# Mirror-Gap Reconciliation Audit Report" in text

    out_json = tmp_path / "audit.json"
    args_json = parser.parse_args(
        [
            "mirror-audit",
            "--data-dir",
            str(tmp_path / "empty_data"),
            "--format",
            "json",
            "--output",
            str(out_json),
        ]
    )
    assert args_json.func(args_json) == 0
    parsed = json.loads(out_json.read_text(encoding="utf-8"))
    assert parsed["summary"]["total_rows"] == 0
