import json

import httpx
import pytest

from scripts import watch_financials as monitor


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.setattr(monitor, "SEC_ISSUERS", [("0000937966", "ASML")])
    monkeypatch.setenv("SEC_USER_AGENT", "private-contact")
    monkeypatch.setattr(monitor.time, "sleep", lambda _: None)
    return monitor.build_default_registry()


def filing(value=100, amended=False):
    row = dict(form="20-F", start="2025-01-01", end="2025-12-31", accn="first", filed="2026-02-01", val=100)
    entries = [row]
    if amended:
        entries.append(dict(row, form="20-F/A", accn="second", filed="2026-03-01", val=value))
    return {"cik": 937966, "facts": {"us-gaap": {
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"EUR": entries, "USD": [dict(row, val=999)]}},
        "NetCashProvidedByUsedInOperatingActivities": {"units": {"EUR": [row]}},
        "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"EUR": [dict(row, val=21)]}},
    }}}


def test_foreign_currency_and_amendment(registry):
    rows = monitor.parse_sec("ASML", filing(), {})
    assert next(r for r in rows if r["metric"] == "FCF")["value"] == 79
    assert all(r["unit"] == "EUR" for r in rows)
    responses = iter([httpx.Response(200, json=filing(), headers={"ETag": '"one"'}),
                      httpx.Response(304), httpx.Response(200, json=filing(90, True)),
                      httpx.Response(200, json=filing(100, True))])

    def handler(request):
        assert request.headers["User-Agent"] == "private-contact"
        response = next(responses)
        if response.status_code == 304:
            assert request.headers["If-None-Match"] == '"one"'
        return response

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        old, report = monitor.watch(client, registry, {})
        assert report["ASML"]["status"] == "baseline"
        state, report = monitor.watch(client, registry, old)
        assert state == old and report["ASML"]["status"] == "unchanged"
        _, report = monitor.watch(client, registry, old)
        assert report["ASML"]["revised"] == ["annual|2025-12-31|2025-01-01|Revenue|EUR"]
        _, report = monitor.watch(client, registry, old)
        assert len(report["ASML"]["refiled"]) == 1 and not report["ASML"]["revised"]
        assert "private-contact" not in json.dumps([state, report])


@pytest.mark.parametrize("code,attempts", [(429, 1), (503, 3), (200, 1)])
def test_failure_preserves_prior(registry, code, attempts):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(code, json=dict(filing(), cik=1))

    old = {"0000937966": {"facts": {"prior": ["digest", "accn"]}}}
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        state, report = monitor.watch(client, registry, old)
        assert state == old and "error" in report["ASML"] and len(calls) == attempts
        registry.app_config["gate_status"]["live_ingestion_enabled"] = False
        with pytest.raises(PermissionError):
            monitor.watch(client, registry, old)


def test_window_requires_enough_later_comparable_periods():
    keys = [f"annual|{year}-12-31|{year}-01-01|Revenue|EUR" for year in range(2020, 2026)]
    assert monitor.outside_window(keys[0], keys[1:])
    assert not monitor.outside_window(keys[0], keys[2:])
    assert not monitor.outside_window(keys[0].replace("EUR", "USD"), keys[1:])
    assert not monitor.outside_window(keys[2], keys[:2] + keys[3:])


def test_alphabet_total_revenue_tag_transition():
    first = dict(form="10-Q", start="2025-01-01", end="2025-03-31", accn="first", filed="2025-04-15", val=50)
    second = dict(first, start="2025-04-01", end="2025-06-30", accn="second", filed="2025-07-15", val=60)
    facts = {
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [first]}},
        "Revenues": {"units": {"USD": [dict(first, val=51), second, dict(second, start="2025-01-01", val=111)]}},
    }
    rows = monitor.parse_sec("Alphabet", {"facts": {"us-gaap": facts}}, {})
    assert [(r["period"], r["value"]) for r in rows] == [("2025-06-30", 60), ("2025-03-31", 51)]
    assert len(monitor.parse_sec("Micron", {"facts": {"us-gaap": facts}}, {})) == 1
