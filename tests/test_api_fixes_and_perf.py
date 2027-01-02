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


def test_oom_load_banner_meta_matches_bundle_without_loading_parquet(demo_app_env: dict[str, Any]) -> None:
    reader_meta = SnapshotReader(demo_app_env["data_dir"])
    with patch("memory_intel.api.snapshot_reader._read_parquet_rows", side_effect=AssertionError("must not read parquet")):
        meta = reader_meta.load_banner_meta()
        # Mutating returned dict must not corrupt the cached copy.
        meta_copy = reader_meta.load_banner_meta()
        meta_copy["warnings"].append("mutated")
        assert reader_meta.load_banner_meta() == meta

    reader_full = SnapshotReader(demo_app_env["data_dir"])
    active = reader_full.load_active()
    assert meta == active.banner_meta()
    assert reader_meta._cached_bundle is None

    reader_meta.invalidate()
    assert reader_meta._cached_meta is None
    assert reader_meta._cached_meta_id is None


def test_mass_conversion_rejects_invalid_denominators() -> None:
    from memory_intel.api.app import _positive_mass_kg

    assert _positive_mass_kg("1.25", "100kg") == 125
    assert _positive_mass_kg(3, "kg") == 3
    assert _positive_mass_kg(3, " KG ") == 3
    assert _positive_mass_kg(1, "pieces") is None
    for bad in (None, True, 0, -2, "na", "NaN", "inf", 1e308):
        assert _positive_mass_kg(bad, "100kg") is None


def test_mass_history_matches_value_to_valid_weight(tmp_path: Path) -> None:
    panel = tmp_path / "history" / "v20261230_120000"
    panel.mkdir(parents=True)
    (panel.parent / "active.txt").write_text(panel.name, encoding="ascii")
    table = pa.table({
        "month": ["2013-12"] * 6 + ["2014-01"] * 2,
        "reporter": ["BE"] * 8,
        "partner": ["US", "JP", "KR", "CA", "AU", "DE", "JP", "US"],
        "flow": ["export"] * 8,
        "hs6": ["854232"] * 8,
        "revision": ["HS2012"] * 8,
        "usd": [1000., 200., 300., 400., 500., 600., 700., 800.],
        "kg": [100., float("nan"), float("inf"), -1., 0., 20., 1e308, 1e308],
        "kg_estimated": [False] * 5 + [True, False, False],
    })
    pq.write_table(table, panel / "panel_test.parquet")
    client = TestClient(create_app(repo_root=REPO_ROOT, data_dir=tmp_path, backups_dir=tmp_path / "backups"))
    response = client.get("/api/overview/history")
    assert response.status_code == 200, response.text[:200]
    assert response.json()["mass_values"] == [
        {"hs6": "854232", "flow": "export", "period": "2013-12", "usd_per_kg": 10.0, "coarse_comext": True}
    ]


def test_oom_health_and_overview_history_avoid_full_snapshot_load(tmp_path: Path) -> None:
    data_dir = tmp_path / "hist_data"
    hist_dir = data_dir / "history"
    vintage = "v20261230_120000"
    panel_dir = hist_dir / vintage
    panel_dir.mkdir(parents=True, exist_ok=True)
    (hist_dir / "active.txt").write_text(vintage, encoding="ascii")

    # Minimal manifest-only snapshot (no parquet files at all).
    snap_id = "snap_20261230_000000_meta"
    snap_dir = data_dir / "snapshots" / snap_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "snapshots" / "last_good.pointer").write_text(snap_id, encoding="utf-8")
    from memory_intel.snapshots.builder import MANIFEST_FILENAME

    (snap_dir / MANIFEST_FILENAME).write_text(
        json.dumps(
            {
                "snapshot_id": snap_id,
                "data_label": "REAL_PARTIAL",
                "is_synthetic": False,
                "created_ts": "2026-12-30T00:00:00Z",
                "source_vintages": {"fx_ecb": "2026-12-30"},
                "warnings": ["partial"],
                "validation_summary": {"errors": 0},
            }
        ),
        encoding="utf-8",
    )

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
            "kg": [10.0, float("inf")],
        }
    )
    pq.write_table(table, panel_dir / "panel_2024.parquet")

    app = create_app(
        repo_root=REPO_ROOT,
        data_dir=data_dir,
        backups_dir=tmp_path / "hist_backups",
    )
    client = TestClient(app, raise_server_exceptions=False)

    with patch.object(SnapshotReader, "load_active", side_effect=AssertionError("must not call load_active")):
        health = client.get("/api/health")
        assert health.status_code == 200
        h = health.json()
        assert h["status"] == "ok"
        assert h["snapshot_id"] == snap_id
        assert h["data_label"] == "REAL_PARTIAL"
        assert h["is_synthetic"] is False
        assert h["validation_summary"] == {"errors": 0}
        assert h["warnings"] == ["partial"]

        ov_hist = client.get("/api/overview/history", params={"compact": "true", "leaders_only": "true"})
        assert ov_hist.status_code == 200
        oh = ov_hist.json()
        assert oh["snapshot_meta"]["snapshot_id"] == f"history:{vintage}"
        assert oh["snapshot_meta"]["data_label"] == "REAL_PARTIAL"
        assert oh["snapshot_meta"]["validation_summary"] == {"errors": 0}
        assert oh["mass_values"] == [
            {"hs6": "854232", "flow": "export", "period": "2024-01", "usd_per_kg": 110.0}
        ]


def test_oom_read_parquet_rows_inplace_cleaning(tmp_path: Path) -> None:
    from memory_intel.api.snapshot_reader import _read_parquet_rows

    p = tmp_path / "dirty.parquet"
    table = pa.table(
        {
            "s": ["ok", None],
            "i": [42, 7],
            "b": [True, False],
            "f": [float("nan"), 3.5],
            "inf": [float("inf"), float("-inf")],
            "lst": [[1.0, float("nan")], [2.0, 3.0]],
        }
    )
    pq.write_table(table, p)
    rows = _read_parquet_rows(p)
    assert len(rows) == 2
    assert rows[0] == {"s": "ok", "i": 42, "b": True, "f": None, "inf": None, "lst": [1.0, None]}
    assert rows[1] == {"s": None, "i": 7, "b": False, "f": 3.5, "inf": None, "lst": [2.0, 3.0]}
    assert _read_parquet_rows(tmp_path / "missing.parquet") == []


def test_oom_history_panel_duckdb_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from memory_intel.orchestration.history_panel import HistoryPanel

    p = tmp_path / "mini.parquet"
    pq.write_table(
        pa.table(
            {
                "month": ["2024-01"],
                "reporter": ["DE"],
                "partner": ["US"],
                "hs6": ["854232"],
                "flow": ["export"],
                "revision": ["HS2022"],
                "euros": [100.0],
                "usd": [110.0],
                "kg": [1.0],
            }
        ),
        p,
    )
    panel = HistoryPanel()
    cur = panel.cursor([str(p)], "routes")
    threads = cur.execute("SELECT current_setting('threads')").fetchone()[0]
    mem = cur.execute("SELECT current_setting('memory_limit')").fetchone()[0]
    assert int(threads) == 2
    assert "MiB" in str(mem) or "MB" in str(mem) or "512" in str(mem)

    monkeypatch.setenv("MEMORY_INTEL_DUCKDB_THREADS", "1")
    monkeypatch.setenv("MEMORY_INTEL_DUCKDB_MEMORY_LIMIT", "256MB")
    panel2 = HistoryPanel()
    cur2 = panel2.cursor([str(p)], "routes")
    assert int(cur2.execute("SELECT current_setting('threads')").fetchone()[0]) == 1

