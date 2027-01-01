import json

import pytest

from scripts.review_sg import build_default_registry, sample, summarize


def fixture(rows, more=False):
    return json.dumps({"Data": dict(id="T010001", unitMeasurement="Thousand Dollars",
                                   rows=rows, isMore=more, nextCursor="two")}).encode()


def test_scoped_search_and_continuation():
    adapter = build_default_registry().create_adapter("trade_sg_singstat")

    def get(url, params, headers):
        assert params["search"] == "854232" and params["searchoption"] == "begins with"
        second = "cursor" in params
        return fixture([dict(period="2025 Jan", hs6Products="854232 - Memory",
                             market="World" if second else "China", tradeType="Merchandise Imports",
                             value=None if second else "0")], not second)

    rows, hashes = sample(adapter, get, "2025-01", "854232")
    assert len(hashes) == 2
    assert summarize(rows)["counts"] == {"MERCHANDISE IMPORTS/HS6/bilateral/reported": 1,
                                         "MERCHANDISE IMPORTS/HS6/world/missing": 1}
    with pytest.raises(ValueError, match="Duplicate"):
        summarize(rows + rows)
    with pytest.raises(ValueError, match="page limit"):
        sample(adapter, get, "2025-01", "854232", 1)
    with pytest.raises(ValueError, match="six-digit"):
        adapter.build_request(search_hs6="8542")


def test_unfiltered_response_is_rejected():
    adapter = build_default_registry().create_adapter("trade_sg_singstat")
    with pytest.raises(ValueError, match="unfiltered"):
        sample(adapter, lambda *_: fixture([dict(hs6Products="100100")]), "2025-01", "854232")


def test_official_import_label_and_broad_search_do_not_duplicate():
    from memory_intel.orchestration.national import hub_month
    from memory_intel.orchestration.wave1 import normalize_singstat_records

    adapter = build_default_registry().create_adapter("trade_sg_singstat")
    base = dict(period="2025 Jan", market="China", tradeType="MERCHANDISE IMPORTS", value="7")
    raw = fixture([dict(base, hs6Products="854232"), dict(base, hs6Products="854231"),
                   dict(base, hs6Products="854232", tradeType="MERCHANDISE EXPORTS")])
    rows = list(hub_month(adapter, lambda *_: raw, "2025-01", ["854232"]))
    assert [(r["flow"], r["amount"], r["valuation"]) for r in rows] == [("import", 7000, "CIF")]
    wave = normalize_singstat_records(adapter.parse(raw, hs_prefixes=("854232",)),
                                      vintage_id="test", raw_artifact_id="fixture")
    assert len(wave) == 1


def test_world_comparison_excludes_child_records():
    adapter = build_default_registry().create_adapter("trade_sg_singstat")
    base = dict(period="2025 Jan", market="China", tradeType="MERCHANDISE IMPORTS",
                hs6Products="854232", value="12")
    rows = adapter.parse(fixture([base, dict(base, market="WORLD"), dict(base, hs8Products="85423201")]))
    assert summarize(rows)["mapped_hs6_checks"]["MERCHANDISE IMPORTS"] == "within_one_percent"
    rows[0]["value"] = 9
    assert summarize(rows)["mapped_hs6_checks"]["MERCHANDISE IMPORTS"] == "review"


def test_singstat_mainland_and_region_are_separate():
    from memory_intel.orchestration.wave1 import normalize_singstat_records

    adapter = build_default_registry().create_adapter("trade_sg_singstat")
    base = dict(period="2025 Jan", tradeType="MERCHANDISE IMPORTS", hs6Products="854232", value="10")
    rows = adapter.parse(fixture([dict(base, market=m) for m in
                                  ("MAINLAND CHINA", "EAST ASIA + TAIWAN", "WORLD")]))
    report = summarize(rows)
    assert not report["unmatched"]
    assert report["regions"] == ["EAST ASIA + TAIWAN"]
    assert report["mapped_hs6_checks"] == {"MERCHANDISE IMPORTS": "within_one_percent"}
    wave = normalize_singstat_records(rows[:1], vintage_id="test", raw_artifact_id="fixture")
    assert wave[0]["partner_code_native"] == "CHN"
    assert wave[0]["flow_code"] == "import"


def test_small_markets_count_separately_and_unknowns_block_release():
    adapter = build_default_registry().create_adapter("trade_sg_singstat")
    base = dict(period="2026 Oct", tradeType="MERCHANDISE IMPORTS", hs6Products="854232", value="1")
    rows = adapter.parse(fixture([dict(base, market=m) for m in
                                  ("COCOS (KEELING) ISLANDS", "WALLIS AND FUTUNA ISLANDS",
                                   "BAHAMAS", "RUSSIAN FEDERATION", "OTHER UNREVIEWED")] +
                                 [dict(base, market="WORLD", value="4")]))
    report = summarize(rows)
    assert report["unmatched"] == ["OTHER UNREVIEWED"]
    assert report["mapped_hs6_checks"]["MERCHANDISE IMPORTS"] == "within_one_percent"


def test_range_limits():
    from scripts.review_sg import window
    assert len(window("2017-01", "2026-10", "854232")) == 118
    assert window("2025-01", "", "all") == ["2025-01"]
    with pytest.raises(ValueError):
        window("2017-01", "2026-10", "all")


def test_singstat_market_codes_match_geography():
    from pathlib import Path
    from memory_intel.orchestration.wave1 import SINGSTAT_MARKETS
    from memory_intel.orchestration.national import resolve_partner

    iso = json.loads((Path(__file__).resolve().parents[1] / "config/geography/iso3166.json").read_text())
    for label, (code, alpha3) in SINGSTAT_MARKETS.items():
        assert iso[code] == alpha3
        assert resolve_partner(dict(reporter="SG", partner_name=label, partner_native=label)) == code
    assert SINGSTAT_MARKETS["CONGO"][0] == "CG"
    assert SINGSTAT_MARKETS["CONGO, THE DEMOCRATIC REPUBLIC OF THE"][0] == "CD"


def test_metadata_and_reclassified_singstat_history():
    from memory_intel.orchestration.singstat_audit import metadata
    from memory_intel.orchestration.national import normalize

    data = dict(id="T010001", frequency="Monthly", uoM="Thousand Dollars", startPeriod="2014 Jan",
                endPeriod="2026 Oct", footnote="ASEAN Harmonised Tariff Nomenclature (AHTN) 2022 version.")
    assert metadata(json.dumps({"Data": {"records": data}}).encode())["first"] == "2014-01"
    data["footnote"] = "Unspecified"
    with pytest.raises(ValueError):
        metadata(json.dumps({"Data": {"records": data}}).encode())
    record = dict(reporter="SG", month="2014-01", partner_name="China", partner_native="China",
                  flow="import", valuation="CIF", native_code="854232", currency="SGD",
                  amount=1200, source_id="trade_sg_singstat")
    assert normalize([record], {("2014-01", "SGD"): .8})[0][0]["revision"] == "HS2022"


def test_check_export_components_and_detail_without_filling_missing():
    from memory_intel.orchestration.singstat_audit import component_checks, needs_review

    def pair(flow, amount):
        return [dict(trade_type_native=flow, partner_name_native="CHINA",
                     product_code_native=code, value=amount) for code in ("854232", "85423200")]
    rows = pair("MERCHANDISE EXPORTS", 3) + pair("DOMESTIC EXPORTS", 3)
    assert component_checks(rows)["exports"] == {"single_reported_component": 1}
    rows += pair("RE-EXPORTS", 0)
    assert component_checks(rows) == {"exports": {"exact": 1}, "hs8": {"exact": 3}}
    rows[-1]["value"] = None
    assert needs_review(component_checks(rows))
    rows[-1]["value"] = rows[-2]["value"] = 1
    assert component_checks(rows)["exports"] == {"mismatch": 1}
    rows[-1]["value"] = float("nan")
    with pytest.raises(ValueError):
        component_checks(rows)


def test_early_singstat_periods_do_not_change_us_census_range():
    from scripts.review_sg import window
    from scripts.action_data import months

    assert len(window("2003-01", "2016-12", "854232")) == 168
    with pytest.raises(ValueError):
        months("2011-01", "2003-01")
    for bad in ("2003-00", "2004-13", "200301"):
        with pytest.raises(ValueError):
            window(bad, "2016-12", "854232")


def test_small_residual_above_one_percent_is_retained():
    from memory_intel.orchestration.singstat_audit import component_checks, needs_review

    records = [dict(trade_type_native=flow, partner_name_native="Japan",
                    product_code_native=code, value=amount)
               for flow, amount in (("DOMESTIC EXPORTS", 6), ("RE-EXPORTS", 2),
                                    ("MERCHANDISE EXPORTS", 9))
               for code in ("854232", "85423200")]
    gaps = []
    assert needs_review(component_checks(records, gaps))
    assert gaps == [dict(market="JAPAN", hs6="854232", test="exports", components=2,
                         delta_sgd="1000", exceeds_one_percent=True, whole_thousands=True)]


def test_empty_product_is_diagnosed_not_filled_as_zero():
    from scripts.review_sg import NoProductRows
    adapter = build_default_registry().create_adapter("trade_sg_singstat")
    raw = fixture([dict(period="2003 Jan", hs4Products="8542 - Circuits", value="100")])
    with pytest.raises(NoProductRows) as error:
        sample(adapter, lambda *_: raw, "2003-01", "854232")
    diagnostic = error.value.diagnostic
    assert diagnostic["levels"] == {4: 1}
    assert diagnostic["period_matches"] == 1 and diagnostic["matching_parents"] == 0
    assert len(diagnostic["sha256"]) == 1
    assert "value" not in diagnostic


def test_native_trace_requires_matching_hash_and_broader_search():
    import hashlib
    from scripts.trace_sg import trace

    adapter = build_default_registry().create_adapter("trade_sg_singstat")
    rows = [dict(period="2009 Mar", market="Canada", tradeType=flow, hs6Products="854232 - IC",
                 value="321") for flow in ("Domestic Exports", "Merchandise Exports")]
    raw = fixture(rows)
    case = dict(month="2009-03", market="CANADA", missing="RE-EXPORTS",
                source_hashes=[hashlib.sha256(raw).hexdigest()])
    calls = []

    def get(url, params, headers):
        calls.append(params["search"])
        if params["search"] == "854232":
            return raw
        if "cursor" not in params:
            return fixture([dict(rows[0], hs6Products="854231 - Other")], more=True)
        return fixture(rows)

    result = trace(adapter, get, case)
    assert result["status"] == "absent_matching_response"
    assert calls == ["854232", "8542", "8542"]
    assert "value" not in json.dumps(result)
    assert trace(adapter, get, dict(case, source_hashes=[]))["status"] == "absent_current_response_changed"
    rows.append(dict(rows[0], tradeType="Re-Exports", hs8Products="85423200 - Memory", value=None))
    assert trace(adapter, get, case)["status"] == "search_disagreement"
    assert trace(adapter, lambda *_: fixture(rows), case)["status"] == "raw_component_present"


def test_native_trace_rejects_partial_response():
    from scripts.trace_sg import raw_slice

    adapter = build_default_registry().create_adapter("trade_sg_singstat")
    with pytest.raises(ValueError, match="continuation"):
        raw_slice(adapter, lambda *_: fixture([], True), "2010-01", "8542")
