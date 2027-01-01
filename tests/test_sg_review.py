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
