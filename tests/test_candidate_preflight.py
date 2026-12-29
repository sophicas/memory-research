import json

import httpx
import pytest

from memory_intel.ingestion.errors import AdapterFetchError
from memory_intel.ingestion.fetcher_service import build_source_fetcher
from memory_intel.ingestion.preflight import candidate_requests, check_candidates


def test_preflight_is_offline_and_secret_free(monkeypatch):
    def refuse(*args, **kwargs):
        pytest.fail("Offline preflight attempted HTTP")

    monkeypatch.setattr(httpx.Client, "send", refuse)
    monkeypatch.setenv("US_CENSUS_API_KEY", "offline-test-marker")
    report = check_candidates("2025-11", "854232")
    assert "offline-test-marker" not in json.dumps(report)
    checks = report["checks"]
    assert checks["trade_us_census"]["env_present"]
    assert checks["trade_jp_estat"]["requests_checked"] == 0
    assert all(not row["access_guard_passed"] for row in checks.values())
    assert check_candidates("2025-11", "854232", "0001")["checks"]["trade_jp_estat"]["requests_checked"] == 1
    with pytest.raises(ValueError):
        candidate_requests("2025-13", "854232")


def test_japan_page_provenance_and_invalid_token(tmp_path, monkeypatch):
    monkeypatch.setenv("JAPAN_ESTAT_APP_ID", "offline-test-marker")
    token = "2"

    def handle(request):
        first = request.url.params["startPosition"] == "1"
        stats = {"RESULT_INF": {"NEXT_KEY": token} if first else {},
                 "DATA_INF": {"VALUE": [{"$": "1" if first else "2"}]}}
        return httpx.Response(200, json={"GET_STATS_DATA": {
            "RESULT": {"STATUS": 0}, "STATISTICAL_DATA": stats}})

    def run(vintage):
        return build_source_fetcher(
            raw_dir=tmp_path, vintage_id=vintage,
            transport_map={"trade_jp_estat": httpx.MockTransport(handle)},
            fetch_params_by_source={"trade_jp_estat": {"stats_data_id": "0001"}},
        )("trade_jp_estat")

    rows = run("offline-one")["observations"]
    assert [r["value"] for r in rows] == [1, 2]
    assert len({r["raw_artifact_id"] for r in rows}) == 2
    assert all(b"offline-test-marker" not in f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())
    token = "invalid"
    with pytest.raises(AdapterFetchError, match="NEXT_KEY"):
        run("offline-two")


def test_hong_kong_mocked_request_through_mapping(tmp_path):
    def handle(request):
        if request.url.path == "/":
            return httpx.Response(200, headers={"Set-Cookie": "session=mock; Path=/"})
        assert request.headers["cookie"] == "session=mock"
        params = request.url.params
        row = {"period": "202511", "freq": "M", "ttype": params["ttype"],
               "cc": "CN", "code": params["code"], "sv": "VCm", "unitEN": "HK$'000", "figure": "12"}
        return httpx.Response(200, json={
            "header": {"status": {"code": 0}, "count": {"noOfRecords": 1}}, "dataSet": [row]})

    source = "trade_hk_csd"
    plans = candidate_requests("2025-11", "854232")[source]
    for params, expected in zip(plans, ["import", "export", "re_export"], strict=True):
        fetch = build_source_fetcher(
            raw_dir=tmp_path, vintage_id="offline-" + expected,
            transport_map={source: httpx.MockTransport(handle)},
            fetch_params_by_source={source: params},
        )
        row, = fetch(source)["observations"]
        assert row["flow_code"] == expected
        assert row["native_value"] == 12000
        assert row["period_key"] == "2025-11"


def test_keyed_range_rejects_invalid_bounds(tmp_path):
    from memory_intel.orchestration.keyed import pull_trade_range

    with pytest.raises(ValueError, match="ordered YYYY-MM"):
        pull_trade_range("2026-02", "2026-01", "854232", tmp_path / ".env", tmp_path)
    with pytest.raises(ValueError, match="six-digit"):
        pull_trade_range("2026-01", "2026-01", "8542", tmp_path / ".env", tmp_path)


def test_range_preserves_both_census_flows_without_overwriting(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from memory_intel.orchestration import keyed

    calls = []
    env = tmp_path / ".env"
    env.write_text("US_CENSUS_API_KEY=offline-test-marker", encoding="utf8")
    adapter = SimpleNamespace(enforce_live_guards=lambda: calls.append("guard"))
    registry = SimpleNamespace(create_adapter=lambda source, env: adapter)
    monkeypatch.setattr(keyed, "build_default_registry", lambda: registry)

    def fetch(adapter, vintage, *, artifact_prefix, time_period, flow, **kwargs):
        calls.append((time_period, flow, artifact_prefix))
        return [SimpleNamespace(http_status=200, is_synthetic=False, records=[{}])], []

    monkeypatch.setattr(keyed, "fetch_all_pages", fetch)
    report = keyed.pull_trade_range("2025-12", "2026-01", "854232", env, tmp_path)
    assert calls[0] == "guard"
    assert [(m, flow) for m, flow, _ in calls[1:]] == [
        (m, flow) for m in ("2025-12", "2026-01") for flow in ("imports", "exports")
    ]
    assert len({prefix for _, _, prefix in calls[1:]}) == 4
    assert report["sources"]["trade_us_census"] == {"status": "ok", "months": 2, "records": 4}
    assert "offline-test-marker" not in json.dumps(report)


def test_japan_uses_year_and_monthly_value_dimension(tmp_path):
    from memory_intel.ingestion.japan_trade import trade_tables, trade_plans, monthly_plan
    from memory_intel.ingestion.registry import build_default_registry

    assert trade_tables(2017) == ("0003313965", "0003313966")
    assert trade_tables(2025) == ("0003425293", "0003425294")
    assert trade_tables(2026) == ("0004049306", "0004049326")
    with pytest.raises(ValueError):
        trade_tables(2027)

    def axis(key, title, pairs):
        return {"@id": key, "@name": title,
                "CLASS": [{"@code": k, "@name": v} for k, v in pairs]}

    folder = tmp_path / "estat_metadata"
    folder.mkdir()
    axes = [
        axis("time", "年", [("2025000000", "2025年")]),
        axis("cat01", "統計品目表の数量・金額", [("01", "累計_金額"), ("02", "1月_数量1"),
                                      ("03", "1月_金額"), ("04", "11月_金額")]),
        axis("cat02", "品目", [("854232", "parent"), ("854232001", "first"),
                            ("854232002", "second"), ("854233001", "other")]),
        axis("cat03", "国", [("105", "中国")]),
    ]
    for sid in trade_tables(2025):
        data = {"GET_META_INFO": {"METADATA_INF": {
            "TABLE_INF": {"@id": sid}, "CLASS_INF": {"CLASS_OBJ": axes}}}}
        (folder / f"{sid}.json").write_text(json.dumps(data), encoding="utf8")
    plans = trade_plans(tmp_path, "auto", "2025-01", "854232")
    assert [p["stats_data_id"] for p in plans] == list(trade_tables(2025))
    adapter = build_default_registry().create_adapter("trade_jp_estat", env={"JAPAN_ESTAT_APP_ID":"dummy"})
    _, params, _ = adapter.build_request(**plans[0])
    assert params["cdTime"] == "2025000000"
    assert params["cdCat01"] == "03"
    assert params["cdCat02"] == "854232001,854232002"
    assert "cdCat03" not in params
    with pytest.raises(ValueError):
        monthly_plan(data, sid, "2025-02", "854232")
    with pytest.raises(ValueError):
        monthly_plan(data, "0003425293", "2025-01", "854232")
    with pytest.raises(ValueError):
        adapter.build_request(stats_data_id=sid, dimensions={"appId":"123"})
