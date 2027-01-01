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


def test_amazon_productive_assets_are_issuer_specific_and_never_summed():
    row = dict(form="10-K", start="2025-01-01", end="2025-12-31",
               accn="first", filed="2026-02-01", val=90)
    gross = "PaymentsToAcquireProductiveAssets"
    cash = "NetCashProvidedByUsedInOperatingActivities"
    fields = {gross: {"units": {"USD": [row]}}, cash: {"units": {"USD": [dict(row, val=120)]}}}
    payload = {"facts": {"us-gaap": fields}}
    assert [r["metric"] for r in monitor.parse_sec("Micron", payload, {})] == ["Operating cash flow"]
    facts = monitor.parse_sec("Amazon", payload, {})
    capex, = [r for r in facts if r["metric"] == "Capex"]
    assert capex["value"] == 90 and capex["concept"] == gross
    assert next(r["value"] for r in facts if r["metric"] == "FCF") == 30
    direct = "PaymentsToAcquirePropertyPlantAndEquipment"
    fields[direct] = {"units": {"USD": [row]}}
    assert [r["concept"] for r in monitor.parse_sec("Amazon", payload, {}) if r["metric"] == "Capex"] == [direct]
    fields[direct]["units"]["USD"] = [dict(row, val=91)]
    with pytest.raises(ValueError, match="Conflicting"):
        monitor.parse_sec("Amazon", payload, {})


def test_cash_quarters_do_not_cross_concept_change():
    first = dict(form="10-Q", start="2025-01-01", end="2025-03-31", fy=2025, fp="Q1",
                 accn="first", filed="2025-04-01", val=10)
    second = dict(first, fp="Q2", end="2025-06-30", accn="second", filed="2025-07-01", val=30)
    entries = [second]
    fields = {"PaymentsToAcquireProductiveAssets": {"units": {"USD": entries}},
              "PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": [first]}}}
    payload = {"facts":{"us-gaap":fields}}
    assert len(monitor.parse_sec("Amazon", payload, {})) == 1
    del fields["PaymentsToAcquirePropertyPlantAndEquipment"]
    entries.append(first)
    assert sorted(r["value"] for r in monitor.parse_sec("Amazon", payload, {})) == [10, 20]


def test_asml_prior_net_sales_keep_eur_and_concept():
    row = dict(form="20-F", start="2016-01-01", end="2016-12-31", accn="old", filed="2017-02-01", val=80)
    fields = {"SalesRevenueNet":{"units":{"EUR":[row],"USD":[dict(row,val=999)]}},
              "Revenues":{"units":{"EUR":[dict(row, accn="later", filed="2018-02-01",val=81)]}}}
    result, = monitor.parse_sec("ASML", {"facts":{"us-gaap":fields}}, {})
    assert (result["unit"], result["value"], result["concept"]) == ("EUR", 81, "Revenues")
    assert result["prior_filings"][0]["concept"] == "SalesRevenueNet"


def test_metric_gaps_require_comparable_fiscal_intervals():
    facts = ["quarterly|2025-03-31|2025-01-01|Revenue|USD",
             "quarterly|2025-06-30|2025-04-01|Revenue|USD",
             "quarterly|2025-03-31|2025-01-01|Capex|USD",
             "quarterly|2025-06-30|2025-04-02|Operating cash flow|USD",
             "quarterly|2025-06-30||Inventory|USD",
             "annual|2024-12-31|2024-01-01|Revenue|USD"]
    coverage = monitor.metric_coverage(facts, "Amazon")
    q = coverage["quarterly"]["metrics"]
    assert q["Inventory"]["status"] == "matched" and q["Inventory"]["comparable"] == 1
    assert q["Operating cash flow"]["status"] == "interval_mismatch"
    assert q["Capex"]["status"] == "behind" and q["Capex"]["comparable"] == 1
    assert q["Capex"]["gaps"] == [dict(start="2025-04-01", end="2025-06-30")]
    assert coverage["annual"]["metrics"]["Capex"]["status"] == "missing"
    assert q["FCF"]["stale"] is None
    assert "quarterly" not in monitor.metric_coverage(facts, "ASML")


def _fy_income():
    def facts(full, nine):
        return {"units": {"USD": [
            dict(start="2024-07-01", end="2025-03-31", form="10-Q", fp="Q3", fy=2025,
                 filed="2025-04-28", accn="third", val=nine),
            dict(start="2024-07-01", end="2025-06-30", form="10-K", fp="FY", fy=2025,
                 filed="2025-07-30", accn="year", val=full),
        ]}}
    return {"facts": {"us-gaap": {
        "RevenueFromContractWithCustomerExcludingAssessedTax": facts(110, 90),
        "GrossProfit": facts(42, 37), "NetIncomeLoss": facts(10, 14),
        "ResearchAndDevelopmentExpense": facts(8, 8), "OperatingIncomeLoss": facts(18, 16),
    }}}


def test_income_q4_matched_fiscal_period_and_evidence():
    rows = monitor.parse_sec("Microsoft", _fy_income(), {})
    q4 = {r["metric"]: r for r in rows if r["basis"] == "quarterly"}
    assert {k:r["value"] for k,r in q4.items()} == {
        "Revenue":20, "Gross profit":5, "Net income":-4, "R&D":0, "Operating income":2, "Gross margin":25}
    assert q4["Gross margin"]["input_filings"] == ["year", "third"]
    assert [v["value"] for v in q4["Revenue"]["cumulative_inputs"]] == [110, 90]
    assert all(r["start"]=="2025-04-01" and r["period"]=="2025-06-30" for r in q4.values())


def test_reported_q4_precedes_calculation_and_does_not_mix_margin_chain():
    payload = _fy_income()
    facts = payload["facts"]["us-gaap"]["GrossProfit"]["units"]["USD"]
    facts.append(dict(facts[-1], start="2025-04-01", val=6))
    rows = [r for r in monitor.parse_sec("Microsoft", payload, {}) if r["basis"]=="quarterly"]
    profit, = [r for r in rows if r["metric"]=="Gross profit"]
    assert profit["value"] == 6 and not profit.get("calculated")
    assert not any(r["metric"]=="Gross margin" for r in rows)


@pytest.mark.parametrize("change", [dict(fy=2024), dict(start="2024-07-02"), dict(fp="Q2"),
                                    dict(accn="year"), dict(filed="2025-08-02")])
def test_q4_rejects_invalid_income_chain(change):
    payload = _fy_income()
    facts = payload["facts"]["us-gaap"]["GrossProfit"]["units"]["USD"]
    facts[0].update(change)
    assert not any(r["metric"]=="Gross profit" and r["basis"]=="quarterly"
                   for r in monitor.parse_sec("Microsoft", payload, {}))


def test_q4_rejects_changed_ytd_comparative():
    payload = _fy_income()
    facts = payload["facts"]["us-gaap"]["GrossProfit"]["units"]["USD"]
    facts.append(dict(facts[0], form="10-Q/A", accn="amended", val=38))
    assert not any(r["metric"]=="Gross profit" and r["basis"]=="quarterly"
                   for r in monitor.parse_sec("Microsoft", payload, {}))


def test_orphan_income_quarter_in_unrelated_annual_filing_does_not_override_matched_chain():
    payload = _fy_income()
    facts = payload["facts"]["us-gaap"]["GrossProfit"]["units"]["USD"]
    facts.append(dict(facts[-1], start="2025-04-01", accn="other", val=700))
    q4, = [r for r in monitor.parse_sec("Microsoft", payload, {})
           if r["basis"]=="quarterly" and r["metric"]=="Gross profit"]
    assert q4["value"] == 5 and q4["calculated"]


@pytest.mark.parametrize("tag", ["GrossProfit", "PaymentsToAcquirePropertyPlantAndEquipment"])
def test_reported_quarters_match_their_own_annual_filing_across_years(tag):
    # The latest annual filing must neither displace nor authorize an older Q4.
    def year(y):
        annual = dict(start=f"{y}-01-01", end=f"{y}-12-31", accn=str(y), form="10-K",
                      filed=f"{y+1}-02-01", fp="FY", fy=y, val=100)
        return [annual, dict(annual, start=f"{y}-10-01", val=y-2000)]

    facts = year(2023) + year(2024)
    facts.append(dict(facts[1], accn="2024", fy=2024, filed="2025-02-01", val=999))
    payload = {"facts":{"us-gaap":{tag:{"units":{"USD":facts}}}}}
    rows = monitor.parse_sec("Western Digital", payload, {})
    assert sorted((r["period"], r["value"]) for r in rows if r["basis"] == "quarterly") == [
        ("2023-12-31", 23), ("2024-12-31", 24)]


def test_wdc_cumulative_cash_cannot_bridge_pre_and_post_separation_filings():
    facts = [
        dict(start="2024-06-29", end="2024-12-27", accn="second", form="10-Q",
             filed="2025-01-31", fp="Q2", fy=2025, val=10),
        dict(start="2024-06-29", end="2025-03-28", accn="third", form="10-Q",
             filed="2025-04-30", fp="Q3", fy=2025, val=20),
    ]
    tag = "NetCashProvidedByUsedInOperatingActivities"
    payload = {"facts":{"us-gaap":{tag:{"units":{"USD":facts}}}}}
    assert monitor.parse_sec("Western Digital", payload, {}) == []
    assert monitor.parse_sec("Microsoft", payload, {})[0]["value"] == 10


def test_research_only_issuer_watch_has_separate_state_and_form_coverage(registry):
    from memory_intel.orchestration.context import SEC_ISSUERS
    from memory_intel.orchestration.sec_candidates import CANDIDATES

    assert len({c.cik for c in CANDIDATES.values()}) == len(CANDIDATES) == 6
    assert not {c.cik for c in CANDIDATES.values()}.intersection(dict(SEC_ISSUERS))
    def handler(request):
        c = next(c for c in CANDIDATES.values() if c.cik in request.url.path)
        assert f"/data/{int(c.cik)}/" in c.reference
        annual = dict(start=c.start, end=c.end, accn=c.accession, form=c.form, val=345678,
                      filed="2026-07-15", fp="FY", fy=2026)
        data = {"cik":int(c.cik),"facts":{"us-gaap":{"Revenues":{"units":{"USD":[annual]}}}}}
        return httpx.Response(200, json=data)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        state, report = monitor.discovery(client, registry, {"unrelated":{}}, {})
    assert set(state) == {c.cik for c in CANDIDATES.values()}
    for name, row in report.items():
        assert row["publication"] == "held_for_review"
        assert row["filing_check"] == "same_filing"
        assert row["first_revenue_end"] == CANDIDATES[name].end
        assert ("quarterly" in row["coverage"]) == (name not in {"Silicon Motion", "Nebius"})
        assert row["coverage"]["annual"]["metrics"]["Revenue"]["status"] == "matched"
    assert report["CoreWeave"]["role"] == report["Nebius"]["role"] != report["Oracle"]["role"]
    from scripts.reconcile_financials import compare_discovery

    controls = [dict(company=name, cik=c.cik, basis="annual", period=c.end, start=c.start, metric="Revenue",
                     unit="USD", expected="345678", filing=c.accession, reference=c.reference)
                for name, c in CANDIDATES.items()]
    audit = dict(checked="test", discovery=report)
    assert compare_discovery(state, audit, controls)["counts"] == {"matched":6}
    with pytest.raises(ValueError):
        compare_discovery(state, audit, controls[:-1])
    controls[0]["expected"] = "345679"
    controls[1]["filing"] = "other"
    controls[2]["cik"] = "wrong"
    report[controls[3]["company"]]["error"] = "request failed"
    assert compare_discovery(state, audit, controls)["counts"] == {
        "matched":2, "mismatch":1, "filing_mismatch":1, "identity_mismatch":1, "unchecked":1}
    assert "345678" not in json.dumps([state])
    assert "private-contact" not in json.dumps([state, report])


@pytest.mark.parametrize("status", [403, 429])
def test_discovery_respects_primary_and_research_quota_stops(registry, status):
    calls = []
    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(status)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        _, skipped = monitor.discovery(client, registry, {}, {"ASML":{"http":status}})
        assert not calls and all(r["status"].startswith("skipped") for r in skipped.values())
        _, partial = monitor.discovery(client, registry, {}, {})
        assert len(calls) == 1
        assert sum(r.get("http") == status for r in partial.values()) == 1
        assert all(r["publication"] == "held_for_review" for r in partial.values())


def test_stale_parser_cache_requires_new_parsing_even_if_http_validator_exists(registry):
    def handler(request):
        assert "If-None-Match" not in request.headers
        assert "If-Modified-Since" not in request.headers
        return httpx.Response(200, json=filing())
    old = {"0000937966":{"facts":monitor.snapshot("ASML", filing()),"etag":"old","modified":"before",
                        "concept_version":4}}
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        state, report = monitor.watch(client, registry, old)
    assert state["0000937966"]["concept_version"] == monitor.PARSER_VERSION
    assert report["ASML"]["status"] == "unchanged"
