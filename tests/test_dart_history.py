from datetime import datetime
from unittest.mock import Mock

import httpx
import pytest

from memory_intel.orchestration import filings


def report(params, cash=100, capex=40):
    year = params["bsns_year"]
    report_id = params["reprt_code"]
    q = filings.DART_REPORTS.index(report_id) + 1
    common = dict(corp_code=params["corp_code"], bsns_year=year, reprt_code=report_id,
                  currency="KRW", rcept_no=f"{year}120100000{q}")
    rows = []
    for section, account, value in [
        ("IS", "Revenue", 400), ("IS", "GrossProfit", 100),
        ("CF", "CashFlowsFromUsedInOperatingActivities", cash),
        ("CF", "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", capex),
    ]:
        interim = q in (2, 3)
        rows.append(dict(common, sj_div=section, account_id="ifrs-full_" + account,
                         thstrm_amount=str(value if not interim else 999),
                         thstrm_add_amount=str(value) if interim else ""))
    return {"status": "000", "list": rows}


def params(q):
    return dict(corp_code="00126380", bsns_year="2025", reprt_code=filings.DART_REPORTS[q-1])


def parse(q, cash, capex):
    p = params(q)
    rows = filings._dart_report(report(p, cash, capex), p, "Samsung Electronics")
    return [dict(r, source="filings_kr_dart", vintage="v1") for r in rows]


def test_quarters_and_cumulative_are_separate():
    reports = {1:parse(1, 100, -40), 2:parse(2, 130, -50), 3:parse(3, 120, -50), 4:parse(4, 200, -80)}
    revenue = {r["basis"]:r["value"] for r in reports[2] if r["metric"] == "Revenue"}
    assert revenue == {"quarterly":999, "ytd":400}
    assert all(r["basis"] == "ytd" for r in reports[2] if r["statement"] == "CF")
    result = filings._dart_cash_quarters(reports)
    assert [r["value"] for r in result if r["metric"] == "FCF"] == [20, -10, 50]
    assert [r["value"] for r in result if r["metric"] == "Capex"] == [-10, 0, -30]
    assert all(r["calculated"] and r["basis"] == "quarterly" for r in result)
    assert [v["value"] for v in result[0]["cumulative_inputs"]] == [-50, -40]


@pytest.mark.parametrize("key,value", [("corp_code","other"), ("bsns_year","2024"),
                                      ("reprt_code","11013"), ("fs_div","OFS"), ("rcept_no","other")])
def test_unexpected_account(key, value):
    payload = report(params(2))
    payload["list"][0][key] = value
    with pytest.raises(ValueError):
        filings._dart_report(payload, params(2), "Samsung Electronics")


def test_no_unverified_cash_and_conflicting_income():
    payload = report(params(2))
    for r in payload["list"]:
        r.pop("thstrm_add_amount")
    rows = filings._dart_report(payload, params(2), "Samsung Electronics")
    assert all(r["statement"] == "IS" and r["basis"] == "quarterly" for r in rows)
    payload["list"].append(dict(payload["list"][0], sj_div="CIS", thstrm_amount="0"))
    with pytest.raises(ValueError, match="Conflicting"):
        filings._dart_report(payload, params(2), "Samsung Electronics")


@pytest.mark.parametrize("key", ["unit", "company", "vintage", "concept", "scope", "period"])
def test_mixed_evidence_does_not_combine(key):
    prior = [dict(r, **{key:"other"}) for r in parse(1, 10, 5)]
    assert filings._dart_cash_quarters({1:prior, 2:parse(2, 20, 8)}) == []


def test_mocked_historical_refresh_and_quota_stop(monkeypatch):
    monkeypatch.setenv("KR_DART_API_KEY", "fixture-only")
    monkeypatch.delenv("JP_EDINET_API_KEY", raising=False)
    clock = Mock()
    clock.now.return_value = datetime(2017, 2, 1)
    monkeypatch.setattr(filings, "datetime", clock)
    requests = []

    def handle(request):
        requests.append(request.url.params)
        if len(requests) == 9:
            return httpx.Response(429)
        return httpx.Response(200, json=report(request.url.params))

    out = dict(vintage="v1", financials=[], unavailable=[])
    writer = Mock()
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        filings.keyed_filings(client, writer, out, start_year=2010)
    assert len(requests) == 9 and requests[0]["bsns_year"] == "2015"
    assert writer.write.call_count == 8 and "429" in str(out["unavailable"])
    assert any(r["period"] == "2015 Q4" and r["metric"] == "FCF" for r in out["financials"])
    assert all("rcpNo=" in r["url"] for r in out["financials"])
    assert "fixture-only" not in str(out) + str(writer.mock_calls)
