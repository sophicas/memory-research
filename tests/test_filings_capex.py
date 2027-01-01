from __future__ import annotations

import io
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from memory_intel.orchestration.filings import find_latest_edinet_doc, parse_dart, parse_edinet
from scripts.refresh_disclosures import build_keyed_coverage


def _make_edinet_zip(rows: list[list[str]], filename: str = "XBRL_TO_CSV/jpcrp030000-asr-001_E35948.csv") -> bytes:
    buf = io.BytesIO()
    content = "\n".join("\t".join(r) for r in rows)
    with ZipFile(buf, "w") as zf:
        zf.writestr(filename, content.encode("utf-16"))
    return buf.getvalue()


def _edinet_row(tag: str, context: str, unit: str, value: str) -> list[str]:
    return [tag, "label", context, "0", "consolidated", "duration", unit, "0", value]


def test_parse_dart_extracts_is_cis_and_cf_metrics():
    payload = {
        "status": "000",
        "list": [
            {
                "sj_div": "CIS",
                "account_id": "ifrs-full_Revenue",
                "currency": "KRW",
                "thstrm_amount": "333,605,938,000,000",
                "rcept_no": "20260310002820",
            },
            {
                "sj_div": "IS",
                "account_id": "dart_OperatingIncomeLoss",
                "currency": "KRW",
                "thstrm_amount": "43,601,051,000,000",
                "rcept_no": "20260310002820",
            },
            {
                "sj_div": "CF",
                "account_id": "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                "currency": "KRW",
                "thstrm_amount": "47,522,179,000,000",
                "rcept_no": "20260310002820",
            },
            {
                "sj_div": "CF",
                "account_id": "ifrs-full_CashFlowsFromUsedInOperatingActivities",
                "currency": "KRW",
                "thstrm_amount": "85,315,148,000,000",
                "rcept_no": "20260310002820",
            },
        ],
    }
    rows = parse_dart(payload, "2025", "Samsung Electronics")
    by_metric = {r["metric"]: r for r in rows}

    assert set(by_metric) == {"Revenue", "Operating income", "Operating margin", "Capex", "Operating cash flow", "FCF"}
    assert by_metric["Operating margin"]["value"] == pytest.approx(100 * 43601051 / 333605938)
    assert by_metric["FCF"]["value"] == 37_792_969_000_000
    assert by_metric["FCF"]["calculated"] is True
    assert by_metric["Revenue"]["value"] == 333_605_938_000_000
    assert by_metric["Revenue"]["statement"] == "CIS"
    assert by_metric["Operating income"]["value"] == 43_601_051_000_000
    assert by_metric["Operating income"]["statement"] == "IS"
    assert by_metric["Capex"]["value"] == 47_522_179_000_000
    assert by_metric["Capex"]["statement"] == "CF"
    assert by_metric["Capex"]["unit"] == "KRW"
    assert by_metric["Capex"]["period"] == "2025"
    assert by_metric["Capex"]["filing"] == "20260310002820"
    assert "property, plant and equipment" in by_metric["Capex"]["note"].lower()
    assert by_metric["Operating cash flow"]["value"] == 85_315_148_000_000
    assert by_metric["Operating cash flow"]["statement"] == "CF"


def test_parse_dart_rejects_bad_status_and_skips_malformed_or_wrong_statement():
    with pytest.raises(ValueError, match="DART returned no accounts"):
        parse_dart({"status": "013", "list": []}, "2025", "Fixture")

    assert parse_dart({"status": "000"}, "2025", "Fixture") == []

    payload = {
        "status": "000",
        "list": [
            # Wrong statement division (Capex in IS, Revenue in CF)
            {
                "sj_div": "IS",
                "account_id": "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                "currency": "KRW",
                "thstrm_amount": "100",
                "rcept_no": "r1",
            },
            {
                "sj_div": "CF",
                "account_id": "ifrs-full_Revenue",
                "currency": "KRW",
                "thstrm_amount": "200",
                "rcept_no": "r1",
            },
            # Malformed amounts / missing required metadata
            {
                "sj_div": "CF",
                "account_id": "ifrs-full_CashFlowsFromUsedInOperatingActivities",
                "currency": "KRW",
                "thstrm_amount": "-",
                "rcept_no": "r1",
            },
            {
                "sj_div": "CF",
                "account_id": "ifrs-full_CashFlowsFromUsedInOperatingActivities",
                "currency": "KRW",
                "thstrm_amount": "not_a_number",
                "rcept_no": "r1",
            },
            {
                "sj_div": "CF",
                "account_id": "ifrs-full_CashFlowsFromUsedInOperatingActivities",
                "currency": "",
                "thstrm_amount": "500",
                "rcept_no": "r1",
            },
            {
                "sj_div": "CF",
                "account_id": "ifrs-full_CashFlowsFromUsedInOperatingActivities",
                "currency": "KRW",
                "thstrm_amount": "500",
                "rcept_no": "",
            },
            # Valid Revenue duplicated across IS and CIS (should dedupe to one)
            {
                "sj_div": "IS",
                "account_id": "ifrs-full_Revenue",
                "currency": "KRW",
                "thstrm_amount": "1,000",
                "rcept_no": "r1",
            },
            {
                "sj_div": "CIS",
                "account_id": "ifrs-full_Revenue",
                "currency": "KRW",
                "thstrm_amount": "1,000",
                "rcept_no": "r1",
            },
        ],
    }
    rows = parse_dart(payload, "2025", "Fixture")
    assert len(rows) == 1
    assert rows[0]["metric"] == "Revenue"
    assert rows[0]["value"] == 1000


def test_parse_edinet_extracts_all_metrics_and_labels_overview_capex():
    csv_rows = [
        _edinet_row("jpcrp_cor:EDINETCodeDEI", "FilingDateInstant", "string", "E35948"),
        _edinet_row("jpcrp_cor:CurrentFiscalYearEndDateDEI", "FilingDateInstant", "string", "2026-03-31"),
        _edinet_row("jpcrp_cor:RevenueIFRSSummaryOfBusinessResults", "CurrentYearDuration", "JPY", "2337628000000"),
        _edinet_row("jpcrp_cor:OperatingProfitLossIFRS", "CurrentYearDuration", "JPY", "870369000000"),
        _edinet_row("jpcrp_cor:ProfitLossAttributableToOwnersOfParentIFRS", "CurrentYearDuration", "JPY", "554490000000"),
        _edinet_row(
            "jpcrp_cor:CashFlowsFromUsedInOperatingActivitiesIFRSSummaryOfBusinessResults",
            "CurrentYearDuration",
            "JPY",
            "616540000000",
        ),
        _edinet_row(
            "jpcrp_cor:CapitalExpendituresOverviewOfCapitalExpendituresEtc",
            "CurrentYearDuration",
            "JPY",
            "283700000000",
        ),
        # Should be ignored: wrong context / currency / malformed value
        _edinet_row("jpcrp_cor:OperatingProfitLossIFRS", "Prior1YearDuration", "JPY", "999"),
        _edinet_row("jpcrp_cor:RevenueIFRS", "CurrentYearDuration", "USD", "888"),
    ]
    rows = parse_edinet(_make_edinet_zip(csv_rows), "S100YJ18")
    by_metric = {r["metric"]: r for r in rows}

    assert set(by_metric) == {
        "Revenue",
        "Operating income",
        "Net income",
        "Operating cash flow",
        "Capex (overview)",
    }
    assert "Capex" not in by_metric
    assert by_metric["Revenue"]["value"] == 2_337_628_000_000
    assert by_metric["Operating income"]["value"] == 870_369_000_000
    assert by_metric["Net income"]["value"] == 554_490_000_000
    assert by_metric["Operating cash flow"]["value"] == 616_540_000_000
    assert by_metric["Capex (overview)"]["value"] == 283_700_000_000
    assert by_metric["Capex (overview)"]["basis"] == "overview_accrual"
    assert "not verified as cash-flow" in by_metric["Capex (overview)"]["note"].lower()
    assert all(r["period"] == "2026-03-31" and r["unit"] == "JPY" and r["filing"] == "S100YJ18" for r in rows)


def test_parse_edinet_handles_non_kioxia_missing_end_date_and_malformed_values():
    other_company = [
        _edinet_row("jpcrp_cor:EDINETCodeDEI", "FilingDateInstant", "string", "E99999"),
        _edinet_row("jpcrp_cor:CurrentFiscalYearEndDateDEI", "FilingDateInstant", "string", "2026-03-31"),
        _edinet_row("jpcrp_cor:RevenueIFRS", "CurrentYearDuration", "JPY", "100"),
    ]
    assert parse_edinet(_make_edinet_zip(other_company), "S100XXXX") == []

    no_end_date = [
        _edinet_row("jpcrp_cor:EDINETCodeDEI", "FilingDateInstant", "string", "E35948"),
        _edinet_row("jpcrp_cor:RevenueIFRS", "CurrentYearDuration", "JPY", "100"),
    ]
    assert parse_edinet(_make_edinet_zip(no_end_date), "S100XXXX") == []

    bad_val_keeps_good = [
        _edinet_row("jpcrp_cor:EDINETCodeDEI", "FilingDateInstant", "string", "E35948"),
        _edinet_row("jpcrp_cor:CurrentFiscalYearEndDateDEI", "FilingDateInstant", "string", "2026-03-31"),
        _edinet_row("jpcrp_cor:RevenueIFRS", "CurrentYearDuration", "JPY", "N/A"),
        _edinet_row("jpcrp_cor:OperatingProfitLossIFRS", "CurrentYearDuration", "JPY", "42000"),
    ]
    rows = parse_edinet(_make_edinet_zip(bad_val_keeps_good), "S100GOOD")
    assert [(r["metric"], r["value"]) for r in rows] == [("Operating income", 42000)]

    non_jpcrp = [
        _edinet_row("jpcrp_cor:EDINETCodeDEI", "FilingDateInstant", "string", "E35948"),
        _edinet_row("jpcrp_cor:CurrentFiscalYearEndDateDEI", "FilingDateInstant", "string", "2026-03-31"),
        _edinet_row("jpcrp_cor:RevenueIFRS", "CurrentYearDuration", "JPY", "100"),
    ]
    assert parse_edinet(_make_edinet_zip(non_jpcrp, filename="other.csv"), "S100XXXX") == []


def test_build_keyed_coverage_reports_missing_and_context_backed_statuses(tmp_path: Path):
    # No keys configured -> all key_required
    missing = build_keyed_coverage(data_root=tmp_path, env={})
    assert len(missing) == 5
    assert all(row["status"] == "key_required" and row["record_count"] == 0 for row in missing)
    wdc = next(row for row in missing if "Western Digital" in row["company"])
    assert "2025-02-21" in wdc["reason"]

    # Populate context store with Micron, WDC, Sandisk, Samsung (no Kioxia yet)
    ctx_dir = tmp_path / "context"
    ctx_dir.mkdir()
    (ctx_dir / "active.txt").write_text("v20261229_test", encoding="ascii")
    (ctx_dir / "v20261229_test.json").write_text(
        json.dumps(
            {
                "financials": [
                    {"company": "Micron", "metric": "Revenue"},
                    {"company": "Micron", "metric": "Capex"},
                    {"company": "Western Digital", "metric": "Revenue"},
                    {"company": "Sandisk", "metric": "Revenue"},
                    {"company": "Samsung Electronics", "metric": "Capex"},
                ]
            }
        ),
        encoding="utf-8",
    )
    fake_secret = "SUPER_SECRET_SENTINEL_VALUE"
    env = {
        "SEC_USER_AGENT": fake_secret,
        "KR_DART_API_KEY": fake_secret,
        "JP_EDINET_API_KEY": fake_secret,
    }
    present = build_keyed_coverage(data_root=tmp_path, env=env)
    assert len(present) == 5
    serialized = json.dumps(present)
    assert fake_secret not in serialized

    by_company = {row["company"]: row for row in present}
    assert by_company["Micron Technology"]["status"] == "in_context_store"
    assert by_company["Micron Technology"]["record_count"] == 2
    assert "data/context/v20261229_test.json" in by_company["Micron Technology"]["reason"]

    for company, identifier in [("Sandisk", "US:2023554"), ("Western Digital", "US:0106040")]:
        assert by_company[company]["status"] == "in_context_store"
        assert by_company[company]["company_id"] == identifier
        assert by_company[company]["record_count"] == 1

    assert by_company["Samsung Electronics"]["status"] == "in_context_store"
    assert by_company["Samsung Electronics"]["record_count"] == 1

    assert by_company["Kioxia Holdings"]["status"] == "configured_pending_context"
    assert by_company["Kioxia Holdings"]["record_count"] == 0


def test_build_keyed_coverage_ignores_traversal_active_txt(tmp_path: Path):
    ctx_dir = tmp_path / "context"
    ctx_dir.mkdir()
    (ctx_dir / "active.txt").write_text("../secret", encoding="ascii")
    rows = build_keyed_coverage(data_root=tmp_path, env={"KR_DART_API_KEY": "present"})
    samsung = next(r for r in rows if r["company"] == "Samsung Electronics")
    assert samsung["status"] == "configured_pending_context"
    assert samsung["record_count"] == 0


def test_find_latest_edinet_doc_selects_latest_valid_annual_report():
    payload = {
        "results": [
            # Wrong issuer
            {"edinetCode": "E99999", "docTypeCode": "120", "docID": "S100ZZZZ", "submitDateTime": "2026-07-01 09:00", "withdrawalStatus": "0"},
            # Wrong docTypeCode (quarterly = 140)
            {"edinetCode": "E35948", "docTypeCode": "140", "docID": "S100QTR1", "submitDateTime": "2026-08-01 09:00", "withdrawalStatus": "0"},
            # Withdrawn annual report (should be ignored)
            {"edinetCode": "E35948", "docTypeCode": "120", "docID": "S100WDRW", "submitDateTime": "2026-09-01 09:00", "withdrawalStatus": "1"},
            # Malformed docID
            {"edinetCode": "E35948", "docTypeCode": "120", "docID": "BAD_ID", "submitDateTime": "2026-09-15 09:00", "withdrawalStatus": "0"},
            # Older valid annual report
            {"edinetCode": "E35948", "docTypeCode": "120", "docID": "S100OLD1", "submitDateTime": "2025-06-25 09:00", "periodEnd": "2025-03-31", "withdrawalStatus": "0"},
            # Latest valid annual report
            {"edinetCode": "E35948", "docTypeCode": "120", "docID": "S100NEW1", "submitDateTime": "2026-06-26 10:30", "periodEnd": "2026-03-31", "withdrawalStatus": "0"},
        ]
    }
    assert find_latest_edinet_doc(payload) == "S100NEW1"
    assert find_latest_edinet_doc({"results": []}) is None
    assert find_latest_edinet_doc(None) is None


def test_parse_edinet_extracts_cashflow_capex_fallback():
    csv_rows = [
        _edinet_row("jpcrp_cor:EDINETCodeDEI", "FilingDateInstant", "string", "E35948"),
        _edinet_row("jpcrp_cor:CurrentFiscalYearEndDateDEI", "FilingDateInstant", "string", "2026-03-31"),
        _edinet_row(
            "jpcrp_cor:CapitalExpendituresOverviewOfCapitalExpendituresEtc",
            "CurrentYearDuration",
            "JPY",
            "283700000000",
        ),
        _edinet_row(
            "jpcrp_cor:PurchaseOfPropertyPlantAndEquipmentInvCFIFRS",
            "CurrentYearDuration",
            "JPY",
            "-241500000000",
        ),
    ]
    rows = parse_edinet(_make_edinet_zip(csv_rows), "S100CF01")
    by_metric = {r["metric"]: r for r in rows}
    assert by_metric["Capex (overview)"]["value"] == 283_700_000_000
    assert by_metric["Capex (overview)"]["basis"] == "overview_accrual"
    assert by_metric["Capex (cash flow)"]["value"] == -241_500_000_000
    assert by_metric["Capex (cash flow)"]["basis"] == "cash_flow_investing"
    assert "property, plant and equipment" in by_metric["Capex (cash flow)"]["note"].lower()



def _annual_rows(end, value):
    return [
        _edinet_row("jpdei_cor:EDINETCodeDEI", "FilingDateInstant", "string", "E35948"),
        _edinet_row("jpdei_cor:CurrentFiscalYearEndDateDEI", "FilingDateInstant", "string", end),
        _edinet_row("jpcrp_cor:RevenueIFRS", "CurrentYearDuration", "JPY", str(value)),
    ]


def test_edinet_comparatives_require_dates_and_consolidated_context():
    rows = _annual_rows("2026-03-31", 15)
    rows.append(_edinet_row("jp:RevenueIFRS", "Prior1YearDuration", "JPY", "0"))
    rows.append(_edinet_row("jp:RevenueIFRS", "Prior2YearDuration", "JPY", "80"))
    rows.append(_edinet_row("jp:RevenueIFRS", "Prior1YearDuration_NonConsolidatedMember", "JPY", "99"))
    assert len(parse_edinet(_make_edinet_zip(rows), "S100TEST")) == 1
    rows.append(_edinet_row("jp:PreviousFiscalYearEndDateDEI", "FilingDateInstant", "string", "2025-03-31"))
    facts = parse_edinet(_make_edinet_zip(rows), "S100TEST")
    assert [(r["period"], r["value"]) for r in facts] == [("2026-03-31", 15), ("2025-03-31", 0)]
    with pytest.raises(ValueError, match="dates"):
        parse_edinet(_make_edinet_zip(rows), "S100TEST", metadata={"periodEnd":"2026-06-30"})
    rows.append(_edinet_row("jp:NetSales", "CurrentYearDuration", "JPY", "20"))
    with pytest.raises(ValueError, match="Conflicting"):
        parse_edinet(_make_edinet_zip(rows), "S100TEST")


def test_edinet_discovery_and_comparative_history(monkeypatch):
    from datetime import datetime
    from unittest.mock import Mock
    import httpx
    from memory_intel.orchestration import filings

    monkeypatch.delenv("KR_DART_API_KEY", raising=False)
    monkeypatch.delenv("JP_EDINET_DOCUMENT_ID", raising=False)
    monkeypatch.setenv("JP_EDINET_API_KEY", "fixture-only")
    clock = Mock()
    clock.now.return_value = datetime(2027, 1, 1)
    monkeypatch.setattr(filings, "datetime", clock)
    dates = {"2026-06-24":"S100YJ18", "2025-06-26":"S100TEST"}
    reports = _annual_rows("2026-03-31", 30)
    for i, value in enumerate([25, 20, 15, 10], 1):
        reports.append(_edinet_row("jp:RevenueIFRS", f"Prior{i}YearDuration", "JPY", str(value)))

    def handler(request):
        if request.url.path.endswith("documents.json"):
            day = request.url.params["date"]
            year = int(day[:4])
            return httpx.Response(200, json={"results":[dict(edinetCode="E35948", docTypeCode="120",
                docID=dates[day], periodStart=f"{year-1}-04-01", periodEnd=f"{year}-03-31",
                submitDateTime=day+" 10:00", csvFlag="1")]})
        data = reports if request.url.path.endswith("S100YJ18") else _annual_rows("2025-03-31", 24)
        return httpx.Response(200, content=_make_edinet_zip(data))

    output = dict(vintage="v1", financials=[], unavailable=[])
    writer = Mock()
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        filings.keyed_filings(client, writer, output)
    assert not output["unavailable"] and writer.write.call_count == 2
    rows = output["financials"]
    assert len(rows) == 5
    assert {r["period"] for r in rows} == {"2026-03-31","2025-03-31","2024-03","2023-03","2022-03"}
    prior = next(r for r in rows if r["period"] == "2025-03-31")
    assert prior["value"] == 25 and prior["prior_filings"][0]["value"] == 24
    assert prior["source_date"] == "2026-06-24" and prior["prior_filings"][0]["source_date"] == "2025-06-26"
    assert prior["url"].endswith("/S100YJ18.pdf")
    assert "fixture-only" not in str(output) + str(writer.mock_calls)


def test_edinet_unordered_disclosures_never_picked_arbitrarily():
    from memory_intel.orchestration.filings import _edinet_history
    first = parse_edinet(_make_edinet_zip(_annual_rows("2025-03-31", 10)), "S100OLD1")
    with pytest.raises(ValueError, match="Ambiguous"):
        list(_edinet_history(first + [dict(first[0], filing="S100NEW1")]))


def test_legacy_combined_coverage_does_not_mask_missing_issuer():
    from memory_intel.orchestration.disclosures import issuer_coverage

    old = {"company_id": "US:0106040/2023554", "status": "in_context_store", "record_count": 10}
    wdc, sndk = issuer_coverage([old], [{"company": "Sandisk"}])
    assert wdc["record_count"] == 0 and wdc["status"] == "configured_pending_context"
    assert sndk["record_count"] == 1 and sndk["status"] == "in_context_store"
    assert old["record_count"] == 10
    assert issuer_coverage([wdc, sndk], []) == [wdc, sndk]
