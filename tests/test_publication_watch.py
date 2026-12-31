from datetime import UTC, datetime
import json

import httpx
import pytest

from scripts import watch_publications as monitor


NOW = datetime(2027, 1, 12, tzinfo=UTC)


def test_comparison():
    assert monitor.months(NOW, 4) == ["2026-09", "2026-10", "2026-11", "2026-12"]
    key = "US/import/2026-12"
    args = (["2026-12"], ["US"])
    zero = {key: {("123", "8542320051"): 0.}}
    empty, _ = monitor.compare({}, {}, *args)
    baseline, changes = monitor.compare(empty, zero, *args)
    assert changes["new"] == [key]
    assert monitor.compare(baseline, zero, *args)[1]["unchanged"] == [key]
    assert monitor.compare(baseline, {}, *args)[1]["lost"] == [key]
    zero[key][("123", "8542320051")] = 1.
    assert monitor.compare(baseline, zero, *args)[1]["revised"] == [key]


@pytest.fixture
def registry(monkeypatch):
    monkeypatch.delenv("JAPAN_ESTAT_APP_ID", raising=False)
    monkeypatch.setenv("US_CENSUS_API_KEY", "private-test-key")
    monkeypatch.setattr(monitor.time, "sleep", lambda _: None)
    return monitor.build_default_registry()


def test_sources(registry):
    def handler(request):
        if request.url.host == "api.census.gov":
            if "exports" in request.url.path or request.url.params["time"] != "2026-11":
                return httpx.Response(204)
            return httpx.Response(200, json=[
                ["I_COMMODITY", "I_COMMODITY_LDESC", "GEN_VAL_MO", "CTY_NAME", "CTY_CODE", "time"],
                ["8542320051", "memory", "0", "Japan", "5880", "2026-11"],
            ])
        dims = dict(freq="M", product="854232", reporter="DE", partner="CN",
                    flow="2", time="2026-10", indicators="VALUE_IN_EUROS")
        return httpx.Response(200, json={
            "id": list(dims), "size": [1] * len(dims), "value": {"0": 500},
            "dimension": {k: {"category": {"index": [v]}} for k, v in dims.items()},
        })

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        state, report = monitor.watch(client, registry, NOW, {}, False)
    assert state["DE/export/2026-10"]["count"] == state["US/import/2026-11"]["count"] == 1
    assert state["US/import/2026-12"]["count"] == 0
    assert report["sources"]["trade_us_census"]["latest_observed"] == "2026-11"
    assert "private-test-key" not in json.dumps([state, report])


def test_failed_sources_do_not_erase_baseline(registry):
    requests = []

    def handler(request):
        requests.append(request.url.host)
        if request.url.host == "api.census.gov":
            raise httpx.ReadTimeout(str(request.url))
        return httpx.Response(429)

    old = {"US/import/2026-12": {"count": 2}}
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        state, report = monitor.watch(client, registry, NOW, old, True)
        registry.app_config["gate_status"]["live_ingestion_enabled"] = False
        with pytest.raises(PermissionError):
            monitor.watch(client, registry, NOW, old, True)
    assert state == old and len(requests) == 4
    assert all("error" in x for x in report["sources"].values())
    assert "private-test-key" not in json.dumps(report)


def test_japan_revision_and_unverified_year(registry, monkeypatch):
    monkeypatch.setenv("JAPAN_ESTAT_APP_ID", "jp-private")
    now = datetime(2027, 2, 1, tzinfo=UTC)
    amount = "0"
    calls = []

    def handler(request):
        if request.url.host != "api.e-stat.go.jp":
            return httpx.Response(429)
        params = request.url.params
        assert params["appId"] == "jp-private"
        table = params["statsDataId"]
        calls.append(table)
        if request.url.path.endswith("getMetaInfo"):
            axes = [
                {"@id": key, "@name": label, "CLASS": [{"@code": code, "@name": name} for code, name in rows]}
                for key, label, rows in [
                    ("time", "年", [("2026000000", "2026年")]),
                    ("cat01", "金額", [(str(m), f"{m}月_金額") for m in range(10, 13)]),
                    ("cat02", "品目", [("854232001", "SRAM")]),
                    ("cat03", "国", [("105", "中国")]),
                ]
            ]
            return httpx.Response(200, json={"GET_META_INFO": {"METADATA_INF": {
                "TABLE_INF": {"@id": table}, "CLASS_INF": {"CLASS_OBJ": axes}}}})
        assert params["cdCat01"] == "10,11,12"
        row = {"@time": "2026000000", "@cat01": "11", "@cat02": "854232001",
               "@cat03": "105", "@unit": "千円", "$": amount if table.endswith("26") else "1"}
        return httpx.Response(200, json={"GET_STATS_DATA": {
            "RESULT": {"STATUS": 0}, "STATISTICAL_DATA": {
                "TABLE_INF": {"@id": table}, "DATA_INF": {"VALUE": [row]}}}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        old = {"JP/import/2027-01": {"count": 7}}
        state, report = monitor.watch(client, registry, now, old, False)
        jp = report["sources"][monitor.JP]
        assert "error" not in jp, jp
        assert len(calls) == 4
        assert jp["unverified_table_months"] == ["2027-01"]
        assert state["JP/import/2027-01"] == old["JP/import/2027-01"]
        assert jp["latest_by_flow"] == {"export": "2026-11", "import": "2026-11"}
        assert jp["release_notes"]["2026-11"]["import"] == "provisional_9_digit"
        assert "jp-private" not in json.dumps([state, report])
        amount = "2"
        _, report = monitor.watch(client, registry, now, state, False)
        assert report["sources"][monitor.JP]["changes"]["revised"] == ["JP/import/2026-11"]
