import json

import httpx
import pytest
import pyarrow as pa
import pyarrow.parquet as pq

from memory_intel.ingestion.registry import build_default_registry
from memory_intel.ingestion.japan_trade import trade_tables
from memory_intel.orchestration.jp_trade import japan_month
from memory_intel.orchestration.national import normalize, hub_month, historical_fx
from memory_intel.orchestration.us_trade import census_month, check_dataweb
from memory_intel.orchestration.news import citations, refresh_signals
from memory_intel.orchestration.history_panel import HistoryPanel
from memory_intel.api.route_metrics import corridor_detail, corridor_memory_detail


def test_sg_pagination_parent_and_reexports():
    def get(url, params, headers):
        page2 = "cursor" in params
        rows = [
            dict(
                hs6Products="854232 - IC",
                hs8Products=code,
                market="CHINA",
                tradeType=kind,
                period="2025 Nov",
                value=v,
            )
            for code, kind, v in (
                [("85423201", "IMPORTS", "1"), ("", "RE-EXPORTS", "3")]
                if page2
                else [("", "IMPORTS", "1"), ("", "DOMESTIC EXPORTS", "2")]
            )
        ]
        return json.dumps(
            {
                "Data": dict(
                    id="T010001",
                    unitMeasurement="Thousand Dollars",
                    isMore=not page2,
                    nextCursor="next",
                    rows=rows,
                )
            }
        ).encode()

    adapter = build_default_registry().create_adapter("trade_sg_singstat")
    rows = list(hub_month(adapter, get, "2025-11", ["854232"]))
    panel, _, rex, excluded = normalize(rows, {("2025-11", "SGD"): 0.75})
    assert not excluded
    assert {r["flow"]: r["usd"] for r in panel} == {"import": 750, "export": 1500}
    assert rex[0]["usd"] == 2250 and rex[0]["re_export_flag"] == "re_export_only"
    assert len(normalize(rows, {("2025-10", "SGD"): 0.75})[-1]) == 4


def test_us_valuation_and_corridor(tmp_path, monkeypatch):
    def get(url, params, headers):
        cols = params["get"].split(",")
        assert params["COMM_LVL"] == "HS10"
        row = ["8542320001", "DRAM", "5700", "CHINA", "15"]
        if "GEN_CIF_MO" in cols:
            row.append("16")
        return json.dumps([cols, row]).encode()

    adapter = build_default_registry().create_adapter(
        "trade_us_census", env={"US_CENSUS_API_KEY": "fixture"}
    )
    panel, detail, _, _ = normalize(census_month(adapter, get, "2026-01", "854232"), {})
    assert [r["valuation"] for r in panel] == ["FAS", "CUSTOMS"]
    assert detail[1]["cif_usd"] == 16
    monkeypatch.setenv("USITC_DATAWEB_API_KEY", "fixture")
    assert check_dataweb(panel, lambda k, t: 15)["checked"] == 2
    folder = tmp_path / "national/v20261201_000000"
    folder.mkdir(parents=True)
    (folder.parent / "active.txt").write_text(folder.name)
    (folder / "manifest.json").write_text("{}")
    pq.write_table(pa.Table.from_pylist(detail), folder / "detail_US_2026-01.parquet")
    pq.write_table(pa.Table.from_pylist(panel), folder / "panel_US_2026-01.parquet")
    with HistoryPanel().cursor([str(folder / "panel_US_2026-01.parquet")], "routes") as con:
        args = ["US"], ["CN"], "USA", "CHN"
        rows = corridor_detail(con, "true", [], *args)
        children = corridor_memory_detail(con, tmp_path, None, rows, *args)
        assert len(children) == 2 and children[0]["native_code"] == "8542320001"
        assert all(c["source_id"] == "trade_us_census" for c in children)


def test_japan_probes_cover_each_table_pair_once():
    from scripts.action_data import japan_probes
    assert japan_probes("2013-01", "2026-10") == {"JP": ["2020-12", "2025-12", "2026-10"]}
    assert japan_probes("2021-01", "2023-02") == {"JP": ["2023-02"]}
    with pytest.raises(ValueError, match="No e-Stat"):
        japan_probes("2013-01", "2016-12")


def test_estat_dimensions_and_boj(tmp_path, monkeypatch):
    def axis(key, name, code, label):
        return {"@id": key, "@name": name, "CLASS": [{"@code": code, "@name": label}]}

    axes = [
        axis("time", "年", "2025000000", "2025年"),
        axis("cat01", "金額", "03", "1月_金額"),
        axis("cat02", "品目", "854232001", "SRAM"),
        axis("cat03", "国", "105", "中国"),
    ]
    from memory_intel.orchestration.asia import PRODUCTS, PROXIES
    from scripts.refresh_national import build
    from scripts.action_data import audit

    axes[2]["CLASS"].extend({"@code": hs+"001", "@name": hs} for hs in PRODUCTS[1:]+PROXIES)
    requested = []
    folder = tmp_path / "estat_metadata"
    folder.mkdir()
    for table in trade_tables(2025):
        (folder / (table + ".json")).write_text(
            json.dumps(
                {
                    "GET_META_INFO": {
                        "METADATA_INF": {"TABLE_INF": {"@id": table}, "CLASS_INF": {"CLASS_OBJ": axes}}
                    }
                }
            )
        )

    def get(url, params, headers):
        if "statsDataId" not in params:
            return json.dumps(
                {
                    "RESULTSET": [
                        {
                            "SERIES_CODE": "FXERM07",
                            "FREQUENCY": "MONTHLY",
                            "UNIT_E": "JPY per USD",
                            "VALUES": {"SURVEY_DATES": [202501], "VALUES": [150]},
                        }
                    ]
                }
            ).encode()
        item = {"@" + a["@id"]: a["CLASS"][0]["@code"] for a in axes}
        item.update({"@unit": "千円", "$": "30"})
        codes = params["cdCat02"].split(",")
        requested.append(codes)
        items = [dict(item, **{"@cat02": code}) for code in codes]
        return json.dumps(
            {
                "GET_STATS_DATA": {
                    "RESULT": {"STATUS": 0},
                    "STATISTICAL_DATA": {
                        "TABLE_INF": {"@id": params["statsDataId"]},
                        "DATA_INF": {"VALUE": items},
                    },
                }
            }
        ).encode()

    registry = build_default_registry()
    rates = historical_fx(registry, get, "2025-01", "2025-01", {"JPY"})
    adapter = registry.create_adapter("trade_jp_estat", env={"JAPAN_ESTAT_APP_ID": "fixture"})
    panel, detail, _, _ = normalize(japan_month(tmp_path, adapter, get, "2025-01", "854232"), rates)
    assert len(panel) == 2 and panel[0]["usd"] == pytest.approx(200)
    assert detail[0]["label"] == "SRAM"

    monkeypatch.setenv("JAPAN_ESTAT_APP_ID", "fixture")
    args = (tmp_path, "2025-01", "2025-01", ["JP"], get, registry)
    vintage = "v20261231_000000"
    folder = build(*args, vintage=vintage)
    plan = {"JP": ["2025-01"]}
    with pytest.raises(ValueError, match="Incomplete product coverage"):
        audit(folder, plan, jp_all_products=True)
    requested.clear()
    build(*args, vintage=vintage, release_resume=True, jp_all_products=True)
    expected = sorted(hs+"001" for hs in PRODUCTS+PROXIES)
    assert requested == [expected, expected]
    audit(folder, plan, jp_all_products=True)
    requested.clear()
    build(*args, vintage=vintage, release_resume=True, jp_all_products=True)
    assert not requested
    manifest = folder / "manifest.json"
    state = json.loads(manifest.read_text())
    del state["JP_202501"]["partner_version"]
    manifest.write_text(json.dumps(state))
    build(*args, vintage=vintage, release_resume=True, jp_all_products=True, remap_partners=True)
    assert requested == [expected, expected]
    requested.clear()
    build(*args, vintage=vintage, release_resume=True, jp_all_products=True, remap_partners=True)
    assert not requested
    with pytest.raises(ValueError, match="Missing or ambiguous"):
        list(japan_month(tmp_path, adapter, get, "2025-01", ("854232", "999999")))


def test_signals_are_citations_only(monkeypatch):
    article = dict(title="Micron DRAM earnings", url="https://example.com/1", body="no-copy")
    rows = list(citations([("a", article), ("b", dict(article, url="https://example.org/2"))]))
    assert len(rows) == 1 and rows[0]["entities"] == ["MU"] and "body" not in rows[0]
    for name in ("FINNHUB", "GNEWS", "MARKETAUX"):
        monkeypatch.setenv(name + "_API_KEY", "fake-test-token")

    def handle(req):
        if "usgs" in req.url.host:
            data = {"features": []}
        elif "meteo" in req.url.host:
            data = {
                "daily": {"time": ["2026-01-01"], "precipitation_sum": [101]},
                "daily_units": {"precipitation_sum": "mm"},
            }
        elif "finnhub" in req.url.host:
            data = [article]
        else:
            data = {"articles": [article], "data": [article]}
        return httpx.Response(200, json=data)

    output = {"unavailable": []}
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        refresh_signals(client, output)
    assert len(output["news"]) == 1 and len(output["hazards"]) == 16
    assert "fake-test-token" not in json.dumps(output)


def test_hk_modes_and_exact_ecb():
    def get(url, params, headers):
        if "ttype" not in params:
            value = 8 if "HKD" in url else 1
            return f"TIME_PERIOD,OBS_VALUE\n2026-01,{value}\n".encode()
        mode = params["ttype"]
        assert mode in ("1", "2", "3")
        return json.dumps(
            dict(
                header=dict(status=dict(code=0), count=dict(noOfRecords=1)),
                dataSet=[
                    dict(
                        period="202601",
                        freq="M",
                        ttype=mode,
                        code="847330",
                        cc="CN",
                        ccDescEN="China",
                        sv="VCm",
                        unitEN="HK$'000",
                        figure="8",
                    )
                ],
            )
        ).encode()

    registry = build_default_registry()
    rates = historical_fx(registry, get, "2026-01", "2026-02", {"HKD"})
    assert ("2026-02", "HKD") not in rates
    adapter = registry.create_adapter("trade_hk_csd")
    panel, _, rex, _ = normalize(hub_month(adapter, get, "2026-01", ["847330"]), rates)
    assert len(panel) == 2 and len(rex) == 1 and rex[0]["usd"] == 1000


def test_dart_no_quarterly_ytd_leak():
    from memory_intel.orchestration.filings import parse_dart

    data = {
        "status": "000",
        "list": [
            dict(
                sj_div=side,
                account_id="ifrs-full_" + field,
                thstrm_amount=str(value),
                currency="KRW",
                rcept_no="filing",
            )
            for side, field, value in [
                ("IS", "Revenue", 100),
                ("IS", "GrossProfit", 30),
                ("CF", "CashFlowsFromUsedInOperatingActivities", 70),
            ]
        ],
    }
    rows = parse_dart(data, "2025", "Samsung", 2)
    assert [r["metric"] for r in rows] == ["Revenue", "Gross profit", "Gross margin"]
    assert rows[-1]["value"] == 30 and rows[-1]["period"] == "2025 Q2"


@pytest.mark.parametrize("rep,code,name,expected", [
    ("US", "2360", "BAHAMAS", "BS"), ("US", "2483", "ST KITTS AND NEVIS", "KN"),
    ("US", "2831", "GUADELOUPE", "GP"), ("US", "2839", "MARTINIQUE", "MQ"),
    ("US", "7881", "MAYOTTE", "YT"), ("US", "7904", "REUNION", "RE"),
    ("US", "7630", "CONGO", "CG"), ("US", "4803", "KOSOVO", "XK"),
    ("JP", "50202", "202_ノルウェー", "NO"), ("JP", "50328", "328_ケイマン諸島(英)", "KY"),
    ("JP", "50626", "626_ミクロネシア", "FM"), ("JP", "50620", "620_グアム(米)", "GU"),
    ("US", "0003", "EUROPEAN UNION", None), ("US", "2XXX", "CENTRAL AMERICA", None),
    ("US", "1234", "CONGO", None), ("JP", "50523", "523_カナリー諸島(西)", None),
    ("JP", "50328", "626_ミクロネシア", None),
])
def test_national_partner_codes(rep, code, name, expected):
    source = "trade_us_census" if rep == "US" else "trade_jp_estat"
    row = dict(source_id=source, reporter=rep, partner_native=code, partner_name=name,
               currency="USD", amount=0, native_code="854232", flow="export",
               month="2026-10", valuation="FOB")
    panel, _, _, excluded = normalize([row], {})
    if expected:
        assert len(panel) == 1 and panel[0]["partner"] == expected
        assert panel[0]["usd"] == 0 and not excluded
    else:
        assert not panel and len(excluded) == 1
