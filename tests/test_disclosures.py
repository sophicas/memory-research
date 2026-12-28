from __future__ import annotations

import json
from pathlib import Path

from scripts.refresh_disclosures import _sk_period

from memory_intel.orchestration.disclosures import load_disclosures


def test_missing_snapshot_is_explicitly_unavailable(tmp_path: Path):
    result = load_disclosures(tmp_path)
    assert result["data_label"] == "UNAVAILABLE"
    assert result["records"] == []
    assert any(x["company"] == "Samsung Electronics" for x in result["coverage"])


def test_loader_rejects_credential_urls_and_bad_bases(tmp_path: Path):
    target = tmp_path / "disclosures"
    target.mkdir()
    row = {
        "company": "Fixture", "company_id": "TW:1", "period": "2026-09-30",
        "basis": "ytd", "metric": "Revenue", "unit": "TWD_thousand", "value": 1,
        "currency": "TWD", "source": "TWSE MOPS",
        "url": "https://openapi.twse.com.tw/v1/opendata/t187ap06_L_ci?api_key=secret",
        "retrieved": "2026-12-28T00:00:00Z", "vintage": "20261228", "source_date": "2026-12-28",
    }
    (target / "active.json").write_text(json.dumps({"schema_version": 1, "vintage": "v", "data_label": "REAL_PARTIAL", "records": [row], "coverage": []}), encoding="utf-8")
    result = load_disclosures(tmp_path)
    assert result["records"] == []
    assert result["data_label"] == "UNAVAILABLE"


def test_valid_record_keeps_native_units_and_period_basis(tmp_path: Path):
    target = tmp_path / "disclosures"
    target.mkdir()
    row = {
        "company": "Fixture", "company_id": "TW:1", "period": "2026-09-30",
        "basis": "ytd", "metric": "Revenue", "unit": "TWD_thousand", "value": 123,
        "currency": "TWD", "source": "TWSE MOPS",
        "url": "https://openapi.twse.com.tw/v1/opendata/t187ap06_L_ci",
        "retrieved": "2026-12-28T00:00:00Z", "vintage": "20261228", "source_date": "2026-12-28",
    }
    (target / "active.json").write_text(json.dumps({"schema_version": 1, "vintage": "v", "data_label": "REAL_PARTIAL", "records": [row], "coverage": []}), encoding="utf-8")
    result = load_disclosures(tmp_path)
    assert result["records"][0]["value"] == 123
    assert result["records"][0]["basis"] == "ytd"


def test_skhynix_slug_periods_are_explicit():
    assert _sk_period("q3-2026-business-results", "2026-10-28T00:00:00") == ("2026-09-30", "quarter")
    slug_fy25 = "-".join(["sk", "hynix", "announces", "fy25", "financial", "results"])
    assert _sk_period(slug_fy25, "2026-01-28T00:00:00") == ("2025-12-31", "annual")
