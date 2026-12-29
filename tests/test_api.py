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
    assert body["gate_1_approved"] is False
    assert body["live_ingestion_enabled"] is False
    assert body["server_bind"] == "127.0.0.1:8000"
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
    assert sources.json()["gate_1_approved"] is False


def test_gate_1_blocks_live_refresh_and_allows_synthetic_refresh(api_client: TestClient) -> None:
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

