"""API tests for the localhost-only FastAPI backend (src/memory_intel/api/)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from memory_intel.api.app import create_app
from memory_intel.orchestration import build_demo_snapshot

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def api_client(tmp_path: Path) -> TestClient:
    """Build an isolated synthetic demo snapshot and return a TestClient."""
    data_dir = tmp_path / "data"
    backups_dir = tmp_path / "backups"
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    (dist_dir / "index.html").write_text(
        "<!doctype html><html><head><script type='module' src='/assets/app.js'></script></head>"
        "<body><div id='root'>SPA SHELL</div></body></html>",
        encoding="utf-8",
    )
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir()
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    job = build_demo_snapshot(
        data_dir=data_dir,
        backups_dir=backups_dir,
        fixtures_dir=REPO_ROOT / "tests" / "fixtures",
    )
    assert job.status == "succeeded"

    app = create_app(
        repo_root=REPO_ROOT,
        data_dir=data_dir,
        backups_dir=backups_dir,
        frontend_dist_dir=dist_dir,
    )
    return TestClient(app)


def test_health_endpoint_and_synthetic_metadata(api_client: TestClient) -> None:
    res = api_client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["is_synthetic"] is True
    assert body["data_label"] == "SYNTHETIC"
    assert body["gate_1_approved"] is True
    assert body["live_ingestion_enabled"] is True
    assert body["configured_server_bind"] == "127.0.0.1:8000"
    assert body["server_bind"] == (body["runtime_server_bind"] or body["configured_server_bind"])
    assert body["frontend_built"] is True
    assert body["snapshot_id"].startswith("snap_")
    # Security headers present
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"


def test_overview_endpoint_returns_kpis_map_and_side_rail(api_client: TestClient) -> None:
    res = api_client.get("/api/overview")
    assert res.status_code == 200
    body = res.json()
    assert body["snapshot_meta"]["is_synthetic"] is True
    assert "SYNTHETIC" in body["snapshot_meta"]["banner_text"]
    assert body["map_join_spec"]["primary_key"] == "ADM0_A3"
    assert body["map_join_spec"]["fallback_key"] == "ISO_A3_EH"
    assert body["map_join_spec"]["forbidden_key"] == "ISO_A2"
    assert body["kpis"]["observation_count"] >= 1
    # M4 (Q15): headline total_trade_usd excludes re-exports/re-imports
    assert body["kpis"]["total_trade_usd"] == pytest.approx(
        body["kpis"]["export_usd"] + body["kpis"]["import_usd"]
    )
    # M5: reporter-only choropleth never double-counts above headline total
    map_total = sum(entry["total_usd"] for entry in body["country_map_values"])
    assert map_total <= body["kpis"]["total_trade_usd"] + 1e-6
    assert isinstance(body["non_mappable_rail"], list)
    assert isinstance(body["deferred_modules"], list)
    assert len(body["deferred_modules"]) >= 1


def test_trade_endpoint_supports_all_11_composable_filters(api_client: TestClient) -> None:
    # Unfiltered baseline
    base = api_client.get("/api/trade")
    assert base.status_code == 200
    base_body = base.json()
    assert base_body["total_count"] >= 1
    # M4 (Q15): re_export/re_import excluded by default
    assert all(
        row["flow_code"] not in ("re_export", "re_import") for row in base_body["rows"]
    )
    with_re = api_client.get("/api/trade", params={"include_reexports": "true"})
    assert with_re.status_code == 200
    assert with_re.json()["total_count"] >= base_body["total_count"]
    assert "rankings" in base_body["aggregations"]
    assert "small_multiples" in base_body["aggregations"]
    assert "corridor_matrix" in base_body["aggregations"]
    assert "composition" in base_body["aggregations"]
    assert "hhi" in base_body["aggregations"]

    # Exercise all 11 query filters individually and composably
    filter_cases = [
        {"date_from": "2025-11"},
        {"date_to": "2025-11"},
        {"reporter": "Korea"},
        {"partner": "China"},
        {"flow": "export"},
        {"hs_code": "854232"},
        {"product_group": "memory"},
        {"source_id": "synth_trade_a"},
        {"valuation_basis": "fob"},
        {"status": "observed_positive"},
        {"search": "Korea"},
    ]
    for params in filter_cases:
        res = api_client.get("/api/trade", params=params)
        assert res.status_code == 200, f"Failed for params={params}"
        body = res.json()
        for key in params:
            assert key in body["active_filters"]

    # Combined narrow filter matching fixture row #1
    combined = api_client.get(
        "/api/trade",
        params={
            "date_from": "2025-11",
            "date_to": "2025-11",
            "reporter": "Korea",
            "partner": "China",
            "flow": "export",
            "hs_code": "854232",
            "product_group": "memory",
            "source_id": "synth_trade_a",
            "valuation_basis": "fob",
            "status": "observed_positive",
            "search": "memories",
            "sort_by": "canonical_usd_value",
            "sort_dir": "desc",
            "page": 1,
            "page_size": 10,
        },
    )
    assert combined.status_code == 200
    cbody = combined.json()
    assert cbody["total_count"] == 1
    assert cbody["rows"][0]["product_code_native"] == "854232"
    assert cbody["rows"][0]["valuation_basis"] == "fob"


def test_mirror_endpoint_and_fob_cif_separation(api_client: TestClient) -> None:
    res = api_client.get("/api/mirror")
    assert res.status_code == 200
    body = res.json()
    assert body["snapshot_meta"]["is_synthetic"] is True
    assert body["trigger_threshold_pct"] == 10.0
    assert "No silent reconciliation" in body["reconciliation_policy"]
    assert "informational" in body["freight_insurance_note"].lower()
    assert body["all_pairs_count"] >= 1

    flagged = api_client.get("/api/mirror", params={"discrepancy_only": "true"})
    assert flagged.status_code == 200
    for pair in flagged.json()["pairs"]:
        assert pair["exceeds_trigger"] is True


def test_evidence_endpoint_shows_blocked_x_api_and_moneyrecipe_lead(api_client: TestClient) -> None:
    res = api_client.get("/api/evidence")
    assert res.status_code == 200
    body = res.json()
    qual_by_id = {s["source_id"]: s for s in body["qualitative_sources"]}
    assert "qual_x_api_v2" in qual_by_id
    assert qual_by_id["qual_x_api_v2"]["status"] == "blocked"
    assert qual_by_id["qual_x_api_v2"]["handles"] == []

    lead_ids = {lead["lead_id"]: lead for lead in body["leads"]}
    assert "lead_moneyrecipe" in lead_ids
    assert lead_ids["lead_moneyrecipe"]["status"] == "UNVERIFIED_LEAD"
    assert lead_ids["lead_moneyrecipe"]["excluded_from_production"] is True


def test_methodology_endpoint_rules_formulas_and_draft_glossary(api_client: TestClient) -> None:
    res = api_client.get("/api/methodology")
    assert res.status_code == 200
    body = res.json()
    assert len(body["validation_rules"]) == 21
    rule_ids = {r["rule_id"] for r in body["validation_rules"]}
    assert "VR-01" in rule_ids and "VR-21" in rule_ids
    assert len(body["formulas"]) >= 4
    assert body["glossary"]["status"] == "draft"
    assert body["glossary"]["total_terms"] >= 200
    assert body["geography"]["map_join_config"]["primary_geojson_property"] == "ADM0_A3"
    # M7: data_dictionary_summary counts computed dynamically
    dd = body["data_dictionary_summary"]
    assert (REPO_ROOT / dd["reference_doc"]).is_file()
    assert dd["validation_rules_count"] == len(body["validation_rules"])
    assert dd["native_fields_count"] == 43
    assert dd["observation_status_states"] == 17
    assert dd["mirror_join_keys"] == 8


def test_briefing_endpoint_has_14_sections_and_explicit_labels(api_client: TestClient) -> None:
    res = api_client.get("/api/briefing")
    assert res.status_code == 200
    body = res.json()
    assert body["section_count"] == 14
    assert len(body["sections"]) == 14
    for section in body["sections"]:
        assert any(
            lbl in section["label"]
            for lbl in ("OBSERVED", "CALCULATED", "ESTIMATED", "INTERPRETATION", "SYNTHETIC")
        )


def test_operator_endpoints_and_audit_chain(api_client: TestClient) -> None:
    snaps = api_client.get("/api/operator/snapshots")
    assert snaps.status_code == 200
    assert snaps.json()["last_good_snapshot_id"].startswith("snap_")

    quar = api_client.get("/api/operator/quarantine")
    assert quar.status_code == 200
    assert "quarantine_queue" in quar.json()

    audit = api_client.get("/api/operator/audit")
    assert audit.status_code == 200
    assert audit.json()["integrity"]["valid"] is True
    assert audit.json()["total_entries"] >= 1

    sources = api_client.get("/api/operator/sources")
    assert sources.status_code == 200
    assert sources.json()["blocked_count"] >= 1
    assert sources.json()["gate_1_approved"] is True


@pytest.mark.parametrize("synthetic", [True, False])
def test_cloud_run_blocks_refresh(api_client, monkeypatch, synthetic):
    monkeypatch.setenv("K_SERVICE", "public")
    res = api_client.post("/api/operator/refresh", json={"synthetic_fixtures": synthetic})
    assert res.status_code == 403
    assert res.json()["detail"] == "Refresh disabled on public endpoint"


def test_gate_1_blocks_live_refresh_and_allows_synthetic_refresh(api_client, monkeypatch):
    from memory_intel.api.catalog_reader import CatalogReader
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setattr(CatalogReader, "load_app_config", lambda self: {
        "gate_status": {"gate_1_approved": False, "live_ingestion_enabled": False}
    })
    # Live refresh MUST be rejected with 403 while Gate 1 is closed
    live_res = api_client.post("/api/operator/refresh", json={"synthetic_fixtures": False})
    assert live_res.status_code == 403
    assert "Gate 1" in live_res.json()["detail"]

    # Synthetic refresh MUST succeed asynchronously and poll to completion
    synth_res = api_client.post("/api/operator/refresh", json={"synthetic_fixtures": True})
    assert synth_res.status_code == 202
    job_id = synth_res.json()["job_id"]
    assert job_id.startswith("job_")

    final_status = None
    for _ in range(50):
        poll = api_client.get(f"/api/operator/refresh/{job_id}")
        assert poll.status_code == 200
        data = poll.json()
        if data["status"] in ("succeeded", "failed"):
            final_status = data
            break
        time.sleep(0.05)

    assert final_status is not None
    assert final_status["status"] == "succeeded"
    assert final_status["is_synthetic"] is True
    assert final_status["progress_pct"] == 100.0
    assert len(final_status["steps"]) == 13


def test_geo_world_serves_natural_earth_geojson_with_adm0_a3(api_client: TestClient) -> None:
    res = api_client.get("/api/geo/world")
    assert res.status_code == 200
    geo = res.json()
    assert geo["type"] == "FeatureCollection"
    assert len(geo["features"]) > 100
    sample_props = geo["features"][0]["properties"]
    assert "ADM0_A3" in sample_props
    assert "ISO_A3_EH" in sample_props


def test_spa_fallback_and_path_safety(api_client: TestClient) -> None:
    for route in ("/", "/trade", "/mirror", "/evidence", "/methodology", "/briefing", "/operator"):
        res = api_client.get(route)
        assert res.status_code == 200
        assert "SPA SHELL" in res.text

    asset = api_client.get("/assets/app.js")
    assert asset.status_code == 200
    assert "console.log('ok')" in asset.text

    # Unknown API route stays 404 (never returns index.html)
    assert api_client.get("/api/does-not-exist").status_code == 404

    # Unsafe job_id rejected
    assert api_client.get("/api/operator/refresh/..%2Fsecret").status_code in (400, 404)
    assert api_client.get("/api/operator/refresh/bad!id").status_code == 400
    assert api_client.get("/api/operator/refresh/job_doesnotexist").status_code == 404

    # Path traversal on static routes rejected
    assert api_client.get("/..%2F..%2Fetc%2Fpasswd").status_code in (400, 404)


def test_real_partial_banner_meta_health_and_briefing(tmp_path: Path) -> None:
    """REAL_PARTIAL snapshots expose vintages, coverage_summary, and honest caveats on API endpoints."""
    import json

    from memory_intel.api.app import create_app

    data_dir = tmp_path / "data"
    snap_dir = data_dir / "snapshots" / "snap_real_partial_test"
    snap_dir.mkdir(parents=True)
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html>SPA</html>", encoding="utf-8")

    manifest = {
        "snapshot_id": "snap_real_partial_test",
        "data_label": "REAL_PARTIAL",
        "is_synthetic": False,
        "created_ts": "2026-12-28T09:31:37Z",
        "source_vintages": {
            "fx_ecb": "v20261228_093112",
            "trade_eurostat_comext": "v20261228_093112",
        },
        "coverage_summary": {
            "scope_note": "Partial keyless Wave 1 coverage (EU + SG + ECB non-TWD FX). Not complete global trade totals.",
            "sources_succeeded": ["fx_ecb", "trade_eurostat_comext"],
            "sources_failed": ["trade_sg_singstat"],
        },
        "validation_summary": {"total_issues": 10, "quarantined_count": 2},
        "stale_sources": [],
        "warnings": ["trade_sg_singstat failed (HTTP 502); no synthetic substitution."],
    }
    (snap_dir / "snapshot_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (data_dir / "snapshots" / "last_good.pointer").write_text("snap_real_partial_test", encoding="utf-8")

    app = create_app(
        repo_root=REPO_ROOT,
        data_dir=data_dir,
        backups_dir=tmp_path / "backups",
        frontend_dist_dir=dist_dir,
    )
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    hj = health.json()
    assert hj["data_label"] == "REAL_PARTIAL"
    assert hj["is_synthetic"] is False
    assert "LIVE PARTIAL DATA" in hj["banner_text"]
    assert hj["source_vintages"]["fx_ecb"] == "v20261228_093112"
    assert hj["coverage_summary"]["sources_failed"] == ["trade_sg_singstat"]
    assert "HTTP 502" in hj["warnings"][0]

    overview = client.get("/api/overview")
    assert overview.status_code == 200
    meta = overview.json()["snapshot_meta"]
    assert meta["source_vintages"]["trade_eurostat_comext"] == "v20261228_093112"
    assert meta["validation_summary"]["quarantined_count"] == 2
    assert meta["coverage_summary"]["scope_note"].startswith("Partial keyless Wave 1")

    briefing = client.get("/api/briefing")
    assert briefing.status_code == 200
    headline = briefing.json()["sections"][0]["content"]
    assert "LIVE PARTIAL DATA — WAVE 1" in headline
    assert "NOT complete global trade totals" in headline



def test_history_counts_each_direction_once_before_filters(api_client, tmp_path, monkeypatch):
    import pyarrow as pa
    import pyarrow.parquet as pq

    folder = tmp_path / "data" / "history" / "v20261201_000000"
    folder.mkdir(parents=True)
    (folder.parent / "active.txt").write_text(folder.name, encoding="ascii")

    def row(reporter, partner, flow, usd, month="2026-01", hs6="854232"):
        return dict(month=month, reporter=reporter, partner=partner, flow=flow,
                    usd=usd, euros=usd, kg=2.0, hs6=hs6, revision="HS2022")

    rows = [
        row("DE", "FR", "export", 100),
        row("FR", "DE", "import", 110),
        row("DE", "FR", "import", 90),  # opposite direction
        row("FR", "DE", "import", 18, hs6="852351"),
        row("DE", "FR", "export", 0, "2026-02"),
        row("FR", "DE", "import", 50, "2026-02"),
        row("FR", "JP", "import", 7, "2026-02"),
        row("EU", "JP", "import", 1000),
        row("FR", "WW", "export", 5000),
        row("FR", "JP", "import", 4, hs6="85423231"),
    ]
    pq.write_table(pa.Table.from_pylist(rows), folder / "panel_test.parquet")

    cn = folder.parents[1] / "cn8" / "v20261201_000000_cn"
    cn.mkdir(parents=True)
    (cn.parent / "active.txt").write_text(cn.name, encoding="ascii")
    pq.write_table(pa.Table.from_pylist([
        dict(month="2026-01", reporter=r, partner=p, flow=f, usd=usd, cn8=code)
        for r, p, f, usd, code in [
            ("DE", "FR", "export", 70, "85423231"),
            ("FR", "DE", "import", 88, "85423231"),
            ("DE", "FR", "import", 80, "85423261"),
            ("DE", "FR", "import", 10, "854232XX"),
            ("DE", "JP", "export", 50, "85423261"),
        ]
    ]), cn / "panel_2026-01.parquet")
    path = "/api/overview/history?corridor=DEU-FRA"
    response = api_client.get("/api/industry/mix").json()
    assert response["cn8_vintage"] == cn.name
    assert {(r["native_code"], r["label"]) for r in response["rows"]} == {
        ("85423231", "DRAM"), ("85423261", "Flash"), ("854232XX", "Unallocated (XX)"),
    }
    pointer = cn.parent / "active.txt"
    for encoding in ("gzip", "identity", "gzip;q=0"):
        cached = api_client.get("/api/industry/mix", headers={"Accept-Encoding": encoding})
        assert (cached.headers.get("content-encoding") == "gzip") == (encoding == "gzip")
        assert "Accept-Encoding" in cached.headers["vary"]
        assert cached.json() == response
    pointer.write_text("v20000101_000000_cn", encoding="ascii")
    assert api_client.get("/api/industry/mix").json()["cn8_vintage"] is None
    pointer.write_text(cn.name, encoding="ascii")
    mix = response["rows"]
    assert {r["label"] for r in mix} == {"DRAM", "Flash", "Unallocated (XX)"}
    assert all(r["source"] == "trade_eurostat_comext" for r in mix)
    for proxy in ("848620", "848690", "847150", "847180"):
        assert api_client.get(path+"&hs6="+proxy).json()["rows"] == []
    from memory_intel.api import route_metrics
    original = route_metrics.corridor_detail
    calls = []

    def tracked(*args, **kwargs):
        calls.append(args[-2:])
        return original(*args, **kwargs)

    monkeypatch.setattr(route_metrics, "corridor_detail", tracked)
    detail = api_client.get(path).json()
    assert api_client.get(path).json() == detail
    assert calls == [("DEU", "FRA")]
    assert api_client.get("/api/overview/history?corridor=FRA-JPN").json() != detail
    assert calls[-1] == ("FRA", "JPN")
    assert sum(r["value_usd"] for r in detail["rows"]) == 208
    assert [(r["origin"], r["label"], r["usd"]) for r in detail["memory_detail"]] == [
        ("DEU", "DRAM", 70), ("FRA", "Flash", 80), ("FRA", "Unallocated (XX)", 10)]
    assert api_client.get(path + "&hs6=852351").json()["memory_detail"] == []
    assert api_client.get(path + "&date_from=2026-02").json()["memory_detail"] == []
    assert detail["periods"] == ["2026-01", "2026-02"]
    assert detail["products"] == ["854232", "852351", "847330"]
    extended = api_client.get(path + "&date_from=2025-11&hs6=core").json()
    assert extended["periods"] == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert extended["products"] == ["854232", "852351"]
    assert all(row["month"] >= "2026-01" for row in extended["rows"])
    assert api_client.get(path + "&date_from=2025-13").status_code == 422
    scoped = api_client.get(path + "&hs6=854232&date_to=2026-01").json()["rows"]
    assert [(r["origin"], r["value_usd"], r["importer_usd"]) for r in scoped] == [
        ("DEU", 100, 110), ("FRA", 90, 90)]
    february = api_client.get(path + "&date_from=2026-02").json()
    assert february["rows"][0]["value_usd"] == 0
    assert february["coverage"] == detail["coverage"]
    assert {r["pair_first"] for r in detail["coverage"] if r["pair_months"]} == {"2026-01"}
    assert all(r["pair_months"] <= r["reporter_months"] for r in detail["coverage"])
    assert api_client.get(path+"&hs6=848690").json()["coverage"] == []
    assert february["previous"] is None  # reverse direction and storage missing
    scope = api_client.get("/api/overview/history?compact=true&date_from=2026-02&hs6=854232").json()
    german = next(x for x in scope["country_map_values"] if x["adm0_a3"] == "DEU")
    assert german["export_usd"] == 0
    assert german["flow_coverage"] == {
        "export": {"first": "2026-02", "last": "2026-02", "count": 1}
    }
    french = next(x for x in scope["partner_map_values"] if x["adm0_a3"] == "FRA")
    assert french["flow_coverage"] == german["flow_coverage"]


    for mode, amount, count in [("routes", 215, 5), ("declarations", 375, 7), ("routes", 215, 5)]:
        args = dict(counting=mode)
        overview = api_client.get("/api/overview/history", params=args).json()
        trade = api_client.get("/api/trade/history", params=args).json()
        assert overview["kpis"]["total_trade_usd"] == trade["aggregations"]["hhi"]["total_usd"] == amount
        assert overview["kpis"]["observation_count"] == trade["total_count"] == count
        assert sum(x["total_usd"] for x in overview["monthly_trend"]) == amount
        assert sum(x["canonical_usd_value"] for x in trade["rows"]) == amount

    for filters, expected in [
        ({"product_group": "memory"}, 197), ({"product_group": "ssd"}, 18),
        ({"product_group": "parts"}, 0), ({"customs_regime": "total"}, 0),
        ({"customs_regime": "direct"}, 215), ({"product_group": "memory", "flow": "export"}, 100),
    ]:
        filtered = api_client.get("/api/trade/history", params=filters).json()
        assert sum(r["canonical_usd_value"] for r in filtered["rows"]) == expected
    for invalid in ["product_group=dram", "product_group=nand", "include_reexports=true"]:
        assert api_client.get("/api/trade/history?" + invalid).status_code == 422

    comparison = overview["comparable_trend"]
    assert comparison["incomplete_reporters"] == ["DE", "FR"]
    assert [x["total_usd"] for x in comparison["monthly"]] == [100, 7]
    assert api_client.get("/api/overview/history?date_from=2026-02").json()["comparable_trend"] is None
    leaders = overview["leading_routes"]
    assert [a["value_usd"] for a in leaders] == [118, 90, 7]
    assert leaders[0]["period_count"] == 2
    assert (leaders[0]["exporter_usd"], leaders[0]["mirror_usd"]) == (100, 18)
    assert (leaders[2]["exporter_usd"], leaders[2]["mirror_usd"]) == (0, 7)
    assert leaders[0]["top_outgoing"] and leaders[0]["top_incoming"]
    assert leaders[0]["export_share"] == 100
    assert leaders[0]["import_share"] == 94.4
    assert leaders[2]["top_outgoing"] and not leaders[2]["top_incoming"]
    gross = api_client.get("/api/overview/history?counting=declarations&leaders_only=true").json()
    assert "all_corridors" not in gross and gross["leading_routes"] == leaders
    feb = api_client.get("/api/overview/history?date_from=2026-02").json()
    assert [a["value_usd"] for a in feb["leading_routes"]] == [7]

    compact = api_client.get("/api/overview/history?compact=true").json()
    assert overview["top_corridors"][0]["periods"] == ["2026-01", "2026-02"]
    assert compact["top_corridors"][0]["period_count"] == 2
    assert compact["all_corridors"] == [
        {key: value for key, value in route.items() if key != "periods"}
        for route in overview["all_corridors"]
    ]
    assert sum(route["value_usd"] for route in compact["all_corridors"]) == 215
    assert api_client.get("/api/overview/history").json()["all_corridors"] == overview["all_corridors"]

    for origin, dest, expected in [("DE", "FR", [100, 0]), ("FR", "DE", [90]), ("JP", "FR", [7])]:
        filters = dict(origin=origin, destination=dest, hs_code="854232")
        trade = api_client.get("/api/trade/history", params=filters).json()
        assert trade["total_count"] == len(expected)
        for country, partner, flow in [(origin, dest, "export"), (dest, origin, "import")]:
            query = dict(country=country, partner=partner, hs6="854232", flow=flow)
            pair = api_client.get("/api/history/pair", params=query).json()
            assert [r[1] for r in pair["series"]] == expected
            assert pair["sources"][0][2] == ("export" if origin == "DE" else "import")
            assert "JP" in pair["countries"]
            if origin == "DE":
                conflict, = pair["zero_conflicts"]
                assert conflict["zero_side"] == "export"
                assert conflict["value_usd"] == 0 and conflict["importer_usd"] == 50
                assert conflict["exporter_evidence"]["valuation"] == "FOB"
                assert conflict["importer_evidence"]["valuation"] == "CIF"
            else:
                assert not pair["zero_conflicts"]

    params = dict(flow="import", reporter="FR", partner="DE", hs_code="854232")
    assert api_client.get("/api/trade/history", params=params).json()["total_count"] == 0
    params["counting"] = "declarations"
    assert api_client.get("/api/trade/history", params=params).json()["total_count"] == 2
    assert api_client.get("/api/overview/history?date_from=2026-02").json()["kpis"]["total_trade_usd"] == 7
    assert api_client.get("/api/overview/history?counting=unknown").status_code == 422


def test_fixed_panel_restores_partner_imports_before_comparison(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from memory_intel.orchestration.history_panel import HistoryPanel, comparable_trend

    path = tmp_path / "tiny.parquet"
    def report(month, rep, partner, flow, value):
        return dict(month=month, reporter=rep, partner=partner, hs6="854232", flow=flow,
                    revision="HS2022", euros=value, usd=value, kg=None)
    pq.write_table(pa.Table.from_pylist([
        report("2025-12", "KR", "DE", "export", 90),
        report("2025-12", "DE", "KR", "import", 100),
        report("2026-01", "DE", "KR", "import", 101),
    ]), path)
    panel = HistoryPanel()
    con = panel.cursor([str(path)], "routes")
    assert con.execute("SELECT sum(usd) FROM panel").fetchone()[0] == 191
    result = comparable_trend(con, "TRUE", [], "routes")
    assert result["incomplete_reporters"] == ["KR"]
    assert result["coverage_changes"] == {"2026-01": {"lost": ["KR"], "added": []}}
    assert [x["total_usd"] for x in result["monthly"]] == [100,101]
    from memory_intel.api.route_metrics import previous_corridor_window
    args = (con, "TRUE", [], ["KR"], ["DE"], "KOR", "DEU", "2026-01", "2026-01", "2025-12")
    row = dict(month="2026-01", origin="KOR", hs6="854232", exporter_usd=None)
    assert previous_corridor_window(*args, [row]) is None  # mirror replaces exporter
    assert previous_corridor_window(*args, [{**row, "exporter_usd": 95}]) == {
        "start": "2025-12", "end": "2025-12", "totals": {"KOR": 90}}
    con.close()


def test_context_exposes_qualitative_sources_without_numeric_merge(api_client):
    response = api_client.get('/api/context')
    assert response.status_code == 200
    sources = response.json()['qualitative_sources']
    assert {row['source_id'] for row in sources} == {'qual_sia', 'qual_wsts'}
    assert all(row['tag'] == 'INTERPRETATION' for row in sources)
    assert all(row['access'] == 'manual citation only' for row in sources)


def test_eu_equipment_separate_from_memory_and_imports(api_client, tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq

    folder = tmp_path / "data/history/v20261201_123456"
    folder.mkdir(parents=True)
    (folder.parent / "active.txt").write_text(folder.name)
    base = dict(reporter="FR", month="2025-01", source_id="trade_eurostat_comext",
                flow="export", hs6="848620", usd=5., partner="JP", revision="HS2022", euros=4., kg=1.)
    pq.write_table(pa.Table.from_pylist([base, dict(base, partner="KR", usd=2.),
                                        dict(base, flow="import", usd=100.)]),
                   folder / "panel_proxy_2025-01.parquet")
    pq.write_table(pa.Table.from_pylist([dict(base, hs6="854232", usd=10.)]),
                   folder / "panel_2025-01.parquet")
    mix = api_client.get("/api/industry/mix").json()
    assert mix["proxy_history_vintage"] == folder.name
    assert mix["proxies"] == [dict(reporter="FR", month="2025-01", source="trade_eurostat_comext",
                                   code="848620", usd=7.)]
    for code, expected in [("core", 10.), ("848620", 5.)]:
        result = api_client.get("/api/overview/history?corridor=FRA-JPN&hs6=" + code).json()
        assert sum(r["exporter_usd"] or 0 for r in result["rows"]) == expected


def test_all_country_codes_have_distinct_globe_routes(api_client, tmp_path):
    import json

    import pyarrow as pa
    import pyarrow.parquet as pq

    geo = REPO_ROOT / "config/geography"
    codes = json.loads((geo / "iso3166.json").read_text())
    mapping = json.loads((geo / "globe.json").read_text(encoding="utf8"))
    folder = tmp_path / "data/history/v20261201_000000"
    folder.mkdir(parents=True)
    (folder.parent / "active.txt").write_text(folder.name, encoding="ascii")
    rows = [dict(month="2026-01", reporter="DE", partner=code, hs6="854232",
                 revision="HS2022", flow="export", usd=1., euros=1., kg=1.)
            for code in codes if code != "DE"]
    pq.write_table(pa.Table.from_pylist(rows), folder / "panel_test.parquet")
    url = "/api/overview/history"
    overview = api_client.get(url + "?compact=true").json()
    actual = {link[1] for link in overview["partner_routes"]}
    actual.update(row["destination"] for row in overview["leading_routes"])
    expected = {mapping["aliases"].get(code, code) for code in codes.values()} - {"DEU"}
    assert len(expected) == len(rows)
    assert actual == expected
    for code in [*mapping["points"], *mapping["aliases"]]:
        detail = api_client.get(url, params={"corridor": "DEU-" + code})
        assert detail.status_code == 200, code
        assert sum(row["exporter_usd"] or 0 for row in detail.json()["rows"]) == 1, code

@pytest.mark.parametrize(("export", "import_", "revision", "expected"), [
    (0, 9, "HS2022", "export"), (8, 0, "HS2022", "import"),
    (0, 0, "HS2022", None), (None, 8, "HS2022", None),
    (0, None, "HS2022", None), (0, 10, "HS2017", None), (7, 0, "", None),
])
def test_zero_side(export, import_, revision, expected):
    from memory_intel.api.route_metrics import zero_side
    assert zero_side(export, import_, {"revision": "HS2022"}, {"revision": revision}) == expected


def test_health_runtime_port_uses_socket_not_host_header(api_client: TestClient):
    with TestClient(api_client.app, base_url="http://127.0.0.1:8912") as client:
        data = client.get("/api/health", headers={"Host":"localhost:9999"}).json()
        assert data["server_bind"] == data["runtime_server_bind"] == "127.0.0.1:8912"
        assert data["configured_server_bind"] == "127.0.0.1:8000"
