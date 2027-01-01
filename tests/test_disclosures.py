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


def _phison(month="2026-10-01", amount=100, issued="2026-11-10"):
    return dict(company="Phison", company_id="TW:8299", metric="Revenue", period=month, basis="month",
                scope="monthly reported revenue", source="TPEx MOPS", unit="TWD", currency="TWD",
                value=amount, retrieved="2026-11-15T00:00:00Z", vintage=issued, source_date=issued,
                url="https://example.org/report")


def test_month_is_retained_without_claiming_new_coverage():
    from scripts.refresh_disclosures import merge_taiwan

    old = _phison()
    new = _phison("2026-11-01", 0, "2026-12-10")
    rows = merge_taiwan([old], [new], [])
    assert [(r["period"], r["value"]) for r in rows] == [("2026-10-01", 100), ("2026-11-01", 0)]
    assert rows[0]["retained"] and "retained" not in old
    coverage = [dict(company_id="TW:8299", status="unavailable", record_count=0)]
    saved = merge_taiwan(rows, [], coverage)
    assert all(r["retained"] for r in saved)
    assert coverage[0] == dict(company_id="TW:8299", status="unavailable", record_count=0,
                              history_count=2, retained_count=2, latest_by_basis={"month":"2026-11-01"})
    reappeared = merge_taiwan(saved, [new], [])
    assert reappeared[1] == new


def test_revision_is_kept_once_and_conflicting_input_is_rejected():
    import pytest
    from scripts.refresh_disclosures import merge_taiwan

    old = _phison()
    new = _phison(amount=0, issued="2026-11-12")
    revised = merge_taiwan([old], [new], [])
    assert len(revised) == 1 and revised[0]["value"] == 0
    assert revised[0]["revisions"][0]["value"] == 100
    assert merge_taiwan(revised, [new], []) == revised
    for patch in [dict(value=77), dict(value=77, source_date=None), dict(source_date="2025-11-10"),
                  dict(source="TWSE MOPS"), dict(currency="USD"), dict(scope="separate"), dict(value=float("nan"))]:
        with pytest.raises(ValueError):
            merge_taiwan([old], [dict(old, **patch)], [])
    with pytest.raises(ValueError):
        merge_taiwan([], [old, old], [])


def test_twse_calendar_and_income_basis():
    from scripts.refresh_disclosures import _period, _roc_date, _num

    for year in ["115", "2026"]:
        assert _period({"年度":year, "季別":"03"}) == ("2026-09-30", "ytd")
        assert _period({"年度":year, "季別":"4"}) == ("2026-12-31", "annual")
        assert _period({"年度":year, "季別":"5"}) == (None, None)
    assert _roc_date("115/11/28") == _roc_date("2026-11-28") == "2026-11-28"
    assert _roc_date("1150229") is None
    assert _num("nan") is None and _num("0") == 0


def test_invalid_baseline_cannot_silently_erase_history(tmp_path):
    import pytest
    from scripts.refresh_disclosures import prior_records

    folder = tmp_path / "disclosures"
    folder.mkdir()
    (folder/"active.json").write_text(json.dumps(dict(schema_version=1, data_label="REAL_PARTIAL",
        vintage="old", records=[_phison(), {}])))
    with pytest.raises(ValueError, match="invalid disclosure history"):
        prior_records(tmp_path)


def test_refresh_keeps_tpex_history_and_monthly_twse_distinct(monkeypatch, tmp_path):
    import sys
    import httpx
    from scripts import refresh_disclosures as refresh

    baseline = tmp_path / "previous"
    target = tmp_path / "new"
    (baseline/"disclosures").mkdir(parents=True)
    (baseline/"disclosures/active.json").write_text(json.dumps(dict(schema_version=1, vintage="v1",
        data_label="REAL_PARTIAL", records=[_phison()])))
    monkeypatch.setattr(sys, "argv", ["refresh", "--baseline", str(baseline), "--root", str(target)])
    monkeypatch.setattr(refresh, "load_dotenv", lambda *args, **kwargs: None)
    monkeypatch.setattr(refresh, "build_keyed_coverage", lambda **kwargs: [])
    monkeypatch.setattr(refresh, "fetch_skhynix", lambda *args: ([], {}))
    monkeypatch.setattr(refresh, "fetch_phison", lambda *args: (None, []))

    def handle(request):
        row = {"公司代號":"2408", "年度":"2026", "季別":"3", "營業收入":"10",
               "資料年月":"115/9", "營業收入-當月營收":"0"}
        return httpx.Response(200, json=[row])

    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(refresh.httpx, "Client", lambda **kwargs: client)
    assert refresh.main() == 0
    output = load_disclosures(target)
    assert {(r["company_id"], r["basis"], r["value"]) for r in output["records"]} == {
        ("TW:8299", "month", 100), ("TW:2408", "month", 0), ("TW:2408", "ytd", 10000)}
    assert all(r["source_date"] is None for r in output["records"] if r["company_id"] == "TW:2408")
    phison = next(c for c in output["coverage"] if c.get("company_id") == "TW:8299")
    assert phison["status"] == "unavailable" and phison["retained_count"] == 1
