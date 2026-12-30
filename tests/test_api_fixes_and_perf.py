"""Tests for backend bug fixes (B1, B2, B6, B8, B10) and optimizations (O3, O5, O6, O7, O8)."""

from __future__ import annotations

import importlib
import json
import threading
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

app_module = importlib.import_module("memory_intel.api.app")
from memory_intel.api.app import create_app
from memory_intel.api.snapshot_reader import SnapshotReader
from memory_intel.orchestration.pipeline import RefreshOrchestrator

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def demo_app_env(tmp_path: Path) -> dict[str, Any]:
    data_dir = tmp_path / "data"
    backups_dir = tmp_path / "backups"
    dist_dir = tmp_path / "dist"
    (dist_dir / "assets" / "flags").mkdir(parents=True, exist_ok=True)
    (dist_dir / "index.html").write_text("<html><body>ok</body></html>", encoding="utf-8")
    (dist_dir / "assets" / "app-Ab12Cd34.js").write_text("console.log(1);", encoding="utf-8")
    (dist_dir / "assets" / "flags" / "jp-B18i8NGa.svg").write_text("<svg/>", encoding="utf-8")
    (dist_dir / "assets" / "flags" / "unhashed.svg").write_text("<svg/>", encoding="utf-8")

    orchestrator = RefreshOrchestrator(
        data_dir=data_dir,
        backups_dir=backups_dir,
        config_path=REPO_ROOT / "config" / "app.yaml",
        fixtures_dir=REPO_ROOT / "tests" / "fixtures",
    )
    job = orchestrator.run_refresh(synthetic_fixtures=True, actor="test_fixes")
    assert job.status == "succeeded"
    app = create_app(
        repo_root=REPO_ROOT,
        data_dir=data_dir,
        backups_dir=backups_dir,
        frontend_dist_dir=dist_dir,
    )
    return {
        "app": app,
        "client": TestClient(app, raise_server_exceptions=False),
        "data_dir": data_dir,
        "dist_dir": dist_dir,
        "snapshot_id": job.snapshot_id,
    }


@pytest.mark.parametrize(
    "endpoint",
    ["/api/briefing/html", "/api/exports/csv", "/api/exports/json"],
)
def test_b1_path_traversal_snapshot_id_returns_400(demo_app_env: dict[str, Any], endpoint: str) -> None:
    client: TestClient = demo_app_env["client"]
    res = client.get(endpoint, params={"snapshot_id": "../../etc/passwd"})
    assert res.status_code == 400
    assert "Invalid snapshot_id" in res.json()["detail"]


@pytest.mark.parametrize(
    "endpoint",
    ["/api/briefing/html", "/api/exports/csv", "/api/exports/json"],
)
def test_b2_nonexistent_snapshot_id_returns_404(demo_app_env: dict[str, Any], endpoint: str) -> None:
    client: TestClient = demo_app_env["client"]
    res = client.get(endpoint, params={"snapshot_id": "nonexistent_snap_id_xyz"})
    assert res.status_code == 404
    assert "Snapshot not found" in res.json()["detail"]


def test_b2_snapshot_reader_raises_file_not_found_for_explicit_missing(demo_app_env: dict[str, Any]) -> None:
    reader = SnapshotReader(demo_app_env["data_dir"])
    with pytest.raises(FileNotFoundError):
        reader.load_snapshot("nonexistent_snap_id_xyz")
    # Omitted snapshot_id still loads active snapshot normally
    active = reader.load_snapshot(None)
    assert active.snapshot_id == demo_app_env["snapshot_id"]


def test_b6_context_logs_and_records_unavailable_on_errors(
    demo_app_env: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    client: TestClient = demo_app_env["client"]
    with (
        patch("memory_intel.orchestration.disclosures.load_disclosures", side_effect=RuntimeError("boom-disc")),
        patch("memory_intel.orchestration.policy.load_policy", side_effect=ValueError("boom-pol")),
    ):
        with caplog.at_level("WARNING", logger=app_module.__name__):
            res = client.get("/api/context")

    assert res.status_code == 200
    unavailable = res.json()["unavailable"]
    sources = {item["source"] for item in unavailable}
    assert "disclosures" in sources
    assert "policy" in sources
    assert any("boom-disc" in item.get("reason", "") for item in unavailable)
    assert any("boom-pol" in item.get("reason", "") for item in unavailable)
    assert "Failed to load disclosures" in caplog.text
    assert "Failed to load policy events" in caplog.text


def test_b8_snapshot_reader_cache_thread_safety(demo_app_env: dict[str, Any]) -> None:
    reader = SnapshotReader(demo_app_env["data_dir"])
    errors: list[BaseException] = []
    barrier = threading.Barrier(6)

    def _worker(idx: int) -> None:
        try:
            barrier.wait(timeout=5)
            for step in range(15):
                if idx == 0 and step % 4 == 0:
                    reader.invalidate()
                bundle = reader.load_active()
                rows = reader.merged_observations(bundle)
                assert bundle.snapshot_id == demo_app_env["snapshot_id"]
                assert isinstance(rows, list)
        except BaseException as exc:  # pragma: no cover - assertion target
            errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    assert not errors


def test_b10_and_o8_trade_history_cache_normalization_and_facets(tmp_path: Path) -> None:
    data_dir = tmp_path / "hist_data"
    hist_dir = data_dir / "history"
    vintage = "v20261230_120000"
    panel_dir = hist_dir / vintage
    panel_dir.mkdir(parents=True, exist_ok=True)
    (hist_dir / "active.txt").write_text(vintage, encoding="ascii")

    table = pa.table(
        {
            "month": ["2024-01", "2024-02"],
            "reporter": ["DE", "JP"],
            "partner": ["US", "KR"],
            "hs6": ["854232", "852351"],
            "flow": ["export", "import"],
            "revision": ["HS2022", "HS2022"],
            "euros": [1000.0, 2000.0],
            "usd": [1100.0, 2150.0],
            "kg": [10.0, 20.0],
        }
    )
    pq.write_table(table, panel_dir / "panel_2024.parquet")

    app = create_app(
        repo_root=REPO_ROOT,
        data_dir=data_dir,
        backups_dir=tmp_path / "hist_backups",
    )
    client = TestClient(app, raise_server_exceptions=False)
    r1 = client.get(
        "/api/trade/history",
        params={"search": "de", "date_from": "2024-01", "date_to": "2024-02"},
    )
    r2 = client.get(
        "/api/trade/history",
        params={"search": "  DE  ", "date_from": " 2024-01 ", "date_to": " 2024-02 "},
    )
    assert r1.status_code == 200
    assert r2.status_code == 200
    # Normalized cache key returns identical cached response content
    assert r1.json() == r2.json()
    assert r1.json()["total_count"] == 1

    # O8 facets check
    facets = r1.json()["facets"]
    assert facets["periods"] == ["2024-01", "2024-02"]
    assert facets["reporters"] == ["DE", "JP"]
    assert facets["partners"] == ["KR", "US"]
    assert facets["flows"] == ["export", "import"]
    assert facets["hs_codes"] == ["852351", "854232"]
    assert facets["classification_revisions"] == ["HS2022"]
    assert facets["source_ids"] == ["trade_eurostat_comext"]
    assert facets["customs_regimes"] == ["direct"]
    assert facets["valuation_bases"] == ["CIF", "FOB"]


def test_o3_exports_json_streams_valid_envelope(demo_app_env: dict[str, Any]) -> None:
    client: TestClient = demo_app_env["client"]
    chunks: list[bytes] = []
    with client.stream("GET", "/api/exports/json?generated_ts=2026-01-01T00:00:00Z") as res:
        assert res.status_code == 200
        assert res.headers["content-type"].startswith("application/json")
        assert "attachment;" in res.headers["content-disposition"]
        for chunk in res.iter_bytes():
            chunks.append(chunk)

    raw = b"".join(chunks)
    payload = json.loads(raw.decode("utf-8"))
    assert payload["generated_ts"] == "2026-01-01T00:00:00Z"
    assert payload["is_synthetic"] is True
    assert payload["row_count"] == len(payload["records"])
    assert "manifest_sha256" in payload


def test_o5_briefing_reuses_overview_cache(demo_app_env: dict[str, Any]) -> None:
    app = demo_app_env["app"]
    client: TestClient = demo_app_env["client"]
    # Warm overview cache
    ov = client.get("/api/overview")
    assert ov.status_code == 200

    # Locate the _overview_cache closure cell used by api_briefing
    briefing_route = next(r for r in app.routes if getattr(r, "path", None) == "/api/briefing")
    freevars = briefing_route.endpoint.__code__.co_freevars
    cache_idx = freevars.index("_overview_cache")
    overview_cache = briefing_route.endpoint.__closure__[cache_idx].cell_contents

    seen_keys: list[Any] = []
    orig_get = overview_cache.get

    def _spy_get(key: Any) -> Any:
        seen_keys.append(key)
        return orig_get(key)

    with patch.object(overview_cache, "get", side_effect=_spy_get):
        br = client.get("/api/briefing")

    assert br.status_code == 200
    assert (demo_app_env["snapshot_id"], "", "") in seen_keys
    data = br.json()
    assert data["section_count"] == len(data["sections"])
    assert data["charts"]["monthly_trend"] == ov.json()["monthly_trend"]


def test_o6_quarantine_optional_pagination(demo_app_env: dict[str, Any]) -> None:
    client: TestClient = demo_app_env["client"]
    # Backwards-compatible unpaginated response
    unpaged = client.get("/api/operator/quarantine")
    assert unpaged.status_code == 200
    full = unpaged.json()
    assert "page" not in full
    assert "page_size" not in full

    # Paginated response
    paged = client.get("/api/operator/quarantine", params={"page": 1, "page_size": 2})
    assert paged.status_code == 200
    p = paged.json()
    assert p["page"] == 1
    assert p["page_size"] == 2
    assert p["total"] == max(full["quarantine_count"], full["issues_count"])
    assert p["quarantine_count"] == full["quarantine_count"]
    assert p["issues_count"] == full["issues_count"]
    assert len(p["quarantine_queue"]) <= 2
    assert len(p["validation_issues"]) <= 2

    # Out-of-range page size rejected
    bad = client.get("/api/operator/quarantine", params={"page": 1, "page_size": 501})
    assert bad.status_code == 422


def test_o7_hashed_flag_svg_gets_immutable_cache_header(demo_app_env: dict[str, Any]) -> None:
    client: TestClient = demo_app_env["client"]
    r_js = client.get("/assets/app-Ab12Cd34.js")
    assert r_js.status_code == 200
    assert r_js.headers["cache-control"] == "public, max-age=31536000, immutable"

    r_flag = client.get("/assets/flags/jp-B18i8NGa.svg")
    assert r_flag.status_code == 200
    assert r_flag.headers["cache-control"] == "public, max-age=31536000, immutable"

    r_unhashed = client.get("/assets/flags/unhashed.svg")
    assert r_unhashed.status_code == 200
    assert r_unhashed.headers["cache-control"] == "no-cache"
