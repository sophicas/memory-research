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


def test_candidate_preserves_other_sources_and_old_periods():
    from scripts.stage_financials import merge, SEC

    def fact(year):
        return dict(source=SEC, company="Alphabet", metric="Revenue", basis="annual", unit="USD",
                    start=f"{year}-01-01", period=f"{year}-12-31", value=year, filing=str(year))

    tw = dict(source="filings_tw_mops", value=0)
    base = dict(vintage="old", financials=[tw, fact(2020), fact(2021), fact(2022)], series=[1])
    fresh = [fact(y) for y in range(2021, 2026)]
    fresh[0]["value"] = 0
    fresh[1]["filing"] = "updated"
    result, audit = merge(base, fresh, "new")
    assert result["financials"] == [tw, fact(2020)] + fresh
    assert result["parent_vintage"] == "old" and result["series"] == [1]
    assert audit == dict(added=3, revised=1, refiled=1, historical=1, other_sources=1)
    assert base["financials"][2]["value"] == 2021
    with pytest.raises(ValueError, match="loss"):
        merge(base, fresh[1:], "new")
    with pytest.raises(ValueError, match="duplicate"):
        merge(base, fresh + fresh, "new")
    with pytest.raises(ValueError, match="unit"):
        merge(dict(base, financials=[fact(2021)]), [dict(fresh[0], unit="EUR")] + fresh[1:], "new")


def test_candidate_checks_exact_sec_values_and_provenance(registry, monkeypatch):
    from scripts import stage_financials as stage
    monkeypatch.setattr(stage, "SEC_ISSUERS", monitor.SEC_ISSUERS)
    state = {"0000937966": {"facts": monitor.snapshot("ASML", filing())}}
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=filing()))) as client:
        rows = stage.collect(client, registry, state, "new")
        assert len(rows) == 4 and all(len(r["sha256"]) == 64 for r in rows)
        assert "private-contact" not in json.dumps(rows)
        state["0000937966"]["facts"] = monitor.snapshot("ASML", filing(80, True))
        with pytest.raises(ValueError, match="Recheck"):
            stage.collect(client, registry, state, "new")


def test_sec_keeps_comparative_values_without_duplicate_totals():
    payload = filing(110, True)
    tag = "RevenueFromContractWithCustomerExcludingAssessedTax"
    entries = payload["facts"]["us-gaap"][tag]["units"]["EUR"]
    entries.extend([entries[0], dict(entries[1], accn="third", filed="2026-04-01")])
    rows = monitor.parse_sec("ASML", payload, {})
    revenue, = [r for r in rows if r["metric"] == "Revenue"]
    assert (revenue["source_date"], revenue["filing"], revenue["value"]) == ("2026-04-01", "third", 110)
    assert [(v["source_date"], v["form"], v["concept"], v["value"]) for v in revenue["prior_filings"]] == [
        ("2026-02-01", "20-F", tag, 100), ("2026-03-01", "20-F/A", tag, 110)]
    assert "prior_filings" not in next(r for r in rows if r["metric"] == "FCF")
    entries.append(dict(entries[0], val=0))
    with pytest.raises(ValueError, match="Conflicting"):
        monitor.parse_sec("ASML", payload, {})


def test_sec_full_history_preserves_older_annual_and_quarterly_facts():
    rows = [dict(form=form, start=f"{y}-01-01", end=f"{y}-{end}", accn=f"{form}-{y}",
                 filed=f"{y+1}-02-01", val=y) for y in range(2007, 2026)
            for form, end in [("10-K", "12-31"), ("10-Q", "03-31")]]
    payload = {"facts": {"us-gaap": {"OperatingIncomeLoss": {"units": {"USD": rows}}}}}
    facts = monitor.parse_sec("Micron", payload, {})
    assert len(facts) == 38 and min(r["period"] for r in facts) == "2007-03-31"


def test_watch_refreshes_legacy_cache_and_detects_earlier_evidence_change(registry):
    payload = filing(110, True)
    old = {"facts": {k: v[:2] for k, v in monitor.snapshot("ASML", payload).items()}, "etag": "old"}

    def handler(request):
        assert "If-None-Match" not in request.headers
        return httpx.Response(200, json=payload)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        current, result = monitor.check(client, "937966", "ASML", old, "test")
        assert current["full_history"] and result["evidence_changed"]
        tag = "RevenueFromContractWithCustomerExcludingAssessedTax"
        entries = payload["facts"]["us-gaap"][tag]["units"]["EUR"]
        entries[0] = dict(entries[0], val=90)
        _, result = monitor.check(client, "937966", "ASML", current, "test")
        assert any("|Revenue|" in k for k in result["evidence_changed"])
        assert not result["revised"]


def test_stage_rejects_missing_prior_accession():
    from scripts.stage_financials import merge, SEC

    rows = monitor.parse_sec("ASML", filing(110, True), {"source": SEC})
    with pytest.raises(ValueError, match="history loss"):
        merge(dict(vintage="old", financials=rows), [dict(r, prior_filings=[]) for r in rows], "new")


def test_stage_counts_prior_value_change_separately():
    from scripts.stage_financials import merge, SEC

    rows = monitor.parse_sec("ASML", filing(110, True), {"source": SEC})
    updated = [dict(r, prior_filings=[dict(v, value=95) for v in r["prior_filings"]])
               if r.get("prior_filings") else r for r in rows]
    _, changes = merge(dict(vintage="old", financials=rows), updated, "new")
    assert changes["evidence_changed"] == 1 and not changes["revised"]
