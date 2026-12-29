import httpx
import pytest

from memory_intel.api.app import _is_non_mappable
from memory_intel.derived.metrics import compute_mirror_counts
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.mirror.engine import MirrorComparisonEngine
from memory_intel.orchestration.context import parse_fred, parse_world_bank, refresh_context
from memory_intel.orchestration.rich import refresh_eu


@pytest.mark.parametrize("key", ["partner_code_native", "partner_entity_id"])
@pytest.mark.parametrize("region", ["EXT_EA", "INT_EA21", "ext_future", "INT_FUTURE"])
def test_regional_totals_do_not_enter_bilateral_kpis(key, region):
    assert _is_non_mappable({key: region})
    assert not _is_non_mappable({key: "XS"})


def test_comparisons_use_derived_dollars_and_mass_basis():
    common = dict(quality_status="observed_positive", period_key="2026-07", frequency="M", classification_revision="HS2022",
                  product_code_native="854232", quantity_1=1, quantity_1_unit="100kg")
    rows = [
        dict(common, observation_id="x", flow_code="export", reporter_code_native="NL", partner_code_native="DE"),
        dict(common, observation_id="m", flow_code="import", reporter_code_native="DE", partner_code_native="NL"),
    ]
    pairs = MirrorComparisonEngine().compare(rows, derived_by_obs_id={
        "x": {"canonical_usd_value": 100}, "m": {"canonical_usd_value": 120}})
    assert pairs[0]["compatibility_status"] == "valid_pair"
    counts = compute_mirror_counts([*pairs, dict(pairs[0], compatibility_status="incompatible_product")])
    assert counts["eligible_trigger_count"] == counts["triggers_count"] == counts["valid_pair_count"] == 1
    assert counts["incompatible_count"] == 1


def test_cbc_exact_file_and_orientation():
    def handler(request):
        assert request.url.params["FileName"] == "BP01M01"
        return httpx.Response(200, json={"data":[["2026M01", 32, 150, 1.2, 8, 1400, None, None, 7,
                                                   None, None, None, None, None, 1.1]]})
    ad = build_default_registry().create_adapter("fx_cbc_twd", transport=httpx.MockTransport(handler))
    rates = {r["currency"]:r["usd_per_native"] for r in ad.fetch("offline").records}
    assert rates["TWD"] == 1/32 and rates["EUR"] == 1.1 and len(rates) == 7


def test_fred_gap_and_refresh_guards(tmp_path):
    assert parse_fred(b"observation_date,A34SNO\n2026-01-01,.\n", "A34SNO") == [["2026-01-01", None]]
    with pytest.raises(ValueError):
        refresh_context(tmp_path)
    with pytest.raises(ValueError):
        refresh_eu(tmp_path, allow_wave1_keyless=False, products=["854232"])


def test_missing_wave2_keys_do_not_pull(tmp_path):
    from memory_intel.orchestration.keyed import pull_trade
    status = pull_trade("2026-07", "854232", tmp_path / ".env", tmp_path)
    assert len(status) == 3 and all(s.startswith("missing") for s in status.values())
    assert not (tmp_path / "raw").exists()


def test_financial_fields_are_period_and_currency_specific():
    from memory_intel.orchestration.context import parse_sec
    from memory_intel.orchestration.filings import parse_dart
    rows = parse_dart({"status": "000", "list": [
        dict(account_id="ifrs-full_Revenue", sj_div="IS", currency="KRW", thstrm_amount="1,234", rcept_no="ref")
    ]}, "2025", "fixture")
    assert rows[0]["unit"] == "KRW" and rows[0]["value"] == 1234
    assert parse_sec("fixture", {"facts":{"us-gaap":{}}}, {}) == []


def test_regional_partner_excluded_when_detail_available():
    from memory_intel.derived.metrics import resolve_disjoint_rows
    rows = [dict(partner_code_native=p, observation_id=p, source_id="trade_eurostat_comext",
                 reporter_code_native="NL", flow_code="import", period_key="2026-07",
                 quality_status="observed_positive", canonical_usd_value=10, product_code_native="854232")
            for p in ["TW", "EXT_EA21", "INT_NEW"]]
    accepted, _ = resolve_disjoint_rows(rows)
    assert [r["observation_id"] for r in accepted] == ["TW"]


def test_sec_annual_comparatives_keep_fiscal_intervals_and_accessions():
    from memory_intel.orchestration.context import parse_sec

    first = dict(form="10-K", start="2024-01-01", end="2024-12-31",
                 accn="first", filed="2025-02-01", val=9)
    facts = {"OperatingIncomeLoss": {"units": {"USD": [
        dict(first, start="2024-10-01", val=123),
        dict(first, form="10-Q", val=987),
        dict(first, filed="2026-02-01", accn="second", val=10),
        first,
        dict(first, start="2025-01-01", end="2025-12-31", filed="2026-02-01",
             accn="second", val=12),
    ]}}}
    rows = parse_sec("fixture", {"facts": {"us-gaap": facts}}, {})
    assert [(r["period"], r["value"]) for r in rows] == [("2025-12-31", 12), ("2024-12-31", 10)]
    assert all(r["filing"] == "second" and r["basis"] == "annual" for r in rows)


def test_parse_world_bank_groups_annual_country_points():
    payload = b"""[{"page":1},[{"countryiso3code":"KOR","date":"2026","value":2.5},{"countryiso3code":"KOR","date":"2016","value":9},{"countryiso3code":"TWN","date":"2025","value":null},{"countryiso3code":"ZZZ","date":"2025","value":4}]]"""
    assert parse_world_bank(payload) == {
        "KOR": [["2026-01-01", 2.5]],
        "TWN": [["2025-01-01", None]],
    }


def test_parse_world_bank_rejects_empty_observations():
    with pytest.raises(ValueError, match="No World Bank observations"):
        parse_world_bank(b'[{"page":1}, []]')
