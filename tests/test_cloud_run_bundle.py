"""Unit tests for Cloud Run source bundle preparation and .gcloudignore rules."""
from __future__ import annotations

import fnmatch
from pathlib import Path

from scripts.prepare_cloud_run_bundle import prepare_bundle


def _make_minimal_source(source: Path) -> None:
    (source / "data" / "snapshots").mkdir(parents=True)
    (source / "data" / "history").mkdir(parents=True)
    (source / "data" / "snapshots" / "last_good.pointer").write_text("snap_1\n", encoding="utf-8")
    (source / "data" / "history" / "active.txt").write_text("v1\n", encoding="utf-8")


def _copy_bundle_runtime(source: Path) -> None:
    import shutil

    repo = Path(__file__).resolve().parents[1]
    ignore = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache")
    for rel in ("src/memory_intel", "config", "assets/geo"):
        dest = source / rel
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(repo / rel, dest, ignore=ignore)
    snap = source / "data" / "snapshots" / "snap_1"
    snap.mkdir(parents=True, exist_ok=True)
    (snap / "snapshot_manifest.json").write_text('{"data_label":"SYNTHETIC"}', encoding="utf-8")


def _gcloudignore_matches(rules: list[str], rel_path: str) -> bool:
    """Evaluate simplified .gcloudignore rules (anchored leading '/', dir trailing '/')."""
    normalized = rel_path.replace("\\", "/").lstrip("/")
    parts = normalized.split("/")
    for raw_rule in rules:
        rule = raw_rule.strip()
        if not rule or rule.startswith("#"):
            continue
        is_dir_rule = rule.endswith("/")
        pattern = rule[:-1] if is_dir_rule else rule
        anchored = pattern.startswith("/")
        pattern = pattern.lstrip("/")
        if anchored:
            if is_dir_rule:
                # Matches a directory at the root path (and anything inside it).
                if normalized == pattern or normalized.startswith(pattern + "/"):
                    return True
            else:
                if fnmatch.fnmatch(normalized, pattern):
                    return True
        else:
            if is_dir_rule:
                # Matches any directory segment with this name (and anything inside it).
                if any(fnmatch.fnmatch(part, pattern) for part in parts):
                    return True
            else:
                if any(fnmatch.fnmatch(part, pattern) for part in parts) or fnmatch.fnmatch(
                    normalized, pattern
                ):
                    return True
    return False


def test_gcloudignore_root_anchors_backups_and_raw(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _make_minimal_source(source)
    bundle = prepare_bundle(source, tmp_path / "bundle")

    lines = [
        line.strip()
        for line in (bundle / ".gcloudignore").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    expected_rules = {
        ".git/",
        ".env*",
        ".venv/",
        "venv/",
        "node_modules/",
        "/backups/",
        "/raw/",
        "/data/raw/",
        "/data/backups/",
        "/data/asia/",
        "__pycache__/",
        ".ruff_cache/",
        ".pytest_cache/",
        "*.pyc",
    }
    assert expected_rules.issubset(set(lines))
    assert "backups/" not in lines
    assert "raw/" not in lines

    # Excluded paths
    assert _gcloudignore_matches(lines, "backups/archive.tar.gz")
    assert _gcloudignore_matches(lines, "raw/dump.json")
    assert _gcloudignore_matches(lines, "data/raw/secret.json")
    assert _gcloudignore_matches(lines, "data/backups/old.duckdb")
    assert _gcloudignore_matches(lines, "data/asia/un_comtrade.parquet")
    assert _gcloudignore_matches(lines, ".env")
    assert _gcloudignore_matches(lines, ".env.local")
    assert _gcloudignore_matches(lines, "node_modules/pkg/index.js")
    assert _gcloudignore_matches(lines, "frontend/node_modules/vite/index.js")
    assert _gcloudignore_matches(lines, "src/memory_intel/__pycache__/app.cpython-313.pyc")
    assert _gcloudignore_matches(lines, "src/.ruff_cache/0.8/cache")
    assert _gcloudignore_matches(lines, "src/.pytest_cache/v/cache")
    assert _gcloudignore_matches(lines, "src/memory_intel/mod.pyc")

    # Package source subdirectories named backups/ or raw/ MUST remain included
    assert not _gcloudignore_matches(lines, "src/memory_intel/backups/manager.py")
    assert not _gcloudignore_matches(lines, "src/memory_intel/backups/__init__.py")
    assert not _gcloudignore_matches(lines, "src/memory_intel/raw/helpers.py")


def test_prepare_bundle_preserves_package_backups_and_skips_node_modules_and_caches(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    _make_minimal_source(source)

    # Required source module that unanchored backups/ previously broke on Cloud Run
    pkg_backups = source / "src" / "memory_intel" / "backups"
    pkg_backups.mkdir(parents=True)
    (pkg_backups / "__init__.py").write_text("", encoding="utf-8")
    (pkg_backups / "manager.py").write_text("VALUE = 1\n", encoding="utf-8")

    # Caches and node_modules that should not be copied into the staged bundle
    (source / "frontend" / "node_modules" / "pkg").mkdir(parents=True)
    (source / "frontend" / "node_modules" / "pkg" / "index.js").write_text("x", encoding="utf-8")
    (source / "frontend" / "dist").mkdir(parents=True)
    (source / "frontend" / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
    (source / "src" / "memory_intel" / "__pycache__").mkdir(parents=True)
    (source / "src" / "memory_intel" / "__pycache__" / "x.pyc").write_bytes(b"pyc")
    (source / "src" / ".pytest_cache").mkdir(parents=True)
    (source / "src" / ".pytest_cache" / "README.md").write_text("cache", encoding="utf-8")
    (source / "src" / ".ruff_cache").mkdir(parents=True)
    (source / "src" / ".ruff_cache" / "CACHEDIR.TAG").write_text("cache", encoding="utf-8")

    # Forbidden root/data directories and secrets
    (source / "backups").mkdir(parents=True)
    (source / "backups" / "root.bak").write_text("bak", encoding="utf-8")
    (source / "data" / "raw").mkdir(parents=True)
    (source / "data" / "raw" / "raw.json").write_text("{}", encoding="utf-8")
    (source / "data" / "backups").mkdir(parents=True)
    (source / "data" / "backups" / "db.bak").write_text("bak", encoding="utf-8")
    (source / "data" / "asia").mkdir(parents=True)
    (source / "data" / "asia" / "restricted.csv").write_text("a,b\n", encoding="utf-8")
    (source / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (source / ".env.local").write_text("SECRET=2\n", encoding="utf-8")

    bundle = prepare_bundle(source, tmp_path / "bundle")

    # Preserved
    assert (bundle / "src" / "memory_intel" / "backups" / "manager.py").is_file()
    assert (bundle / "frontend" / "dist" / "index.html").is_file()
    assert (bundle / "data" / "snapshots" / "last_good.pointer").is_file()
    assert (bundle / "data" / "history" / "active.txt").is_file()

    # Excluded from staging
    assert not (bundle / "frontend" / "node_modules").exists()
    assert not (bundle / "src" / "memory_intel" / "__pycache__").exists()
    assert not (bundle / "src" / ".pytest_cache").exists()
    assert not (bundle / "src" / ".ruff_cache").exists()
    assert not (bundle / "backups").exists()
    assert not (bundle / "data" / "raw").exists()
    assert not (bundle / "data" / "backups").exists()
    assert not (bundle / "data" / "asia").exists()
    assert not (bundle / ".env").exists()
    assert not (bundle / ".env.local").exists()


def test_bundle_includes_only_promoted_cn8(tmp_path):
    import pytest
    source = tmp_path / "src"
    _make_minimal_source(source)
    cn = source / "data" / "cn8"
    version = cn / "v20261231_010203_cn"
    version.mkdir(parents=True)
    (cn / "active.txt").write_text(version.name)
    (version / "manifest.json").write_text("{}")
    import pyarrow as pa
    import pyarrow.parquet as pq
    panel = version / "panel_2022-01.parquet"
    pq.write_table(pa.table({"cn8": ["85423231"]}), panel)
    (cn / "draft").mkdir()
    (version / "private.txt").touch()
    dest = tmp_path / "bundle"
    prepare_bundle(source, dest)
    copied = dest / "data" / "cn8"
    assert (copied / version.name / "panel_2022-01.parquet").exists()
    assert not (copied / "draft").exists()
    assert not (copied / version.name / "private.txt").exists()
    (source / "data/history/panel_comtrade_any.parquet").touch()
    with pytest.raises(ValueError, match="Comtrade"):
        prepare_bundle(source, tmp_path / "blocked")

    (source / "data/history/panel_comtrade_any.parquet").unlink()
    for path in (source / "data/snapshots/trade.parquet", panel):
        pq.write_table(pa.table({"source_id": ["trade_eurostat_comext", "trade_un_comtrade"]}), path)
        with pytest.raises(ValueError, match="Comtrade rows"):
            prepare_bundle(source, tmp_path / "mixed")
        assert not (tmp_path / "mixed").exists()
        path.unlink()


def test_prepared_history_matches_aliases_mirrors_zeros_and_rejects_stale_cache(tmp_path, monkeypatch):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from memory_intel.orchestration.history_panel import HistoryPanel
    from scripts.prepare_cloud_run_bundle import refresh_bundle_overview, verify_staged_bundle

    source = tmp_path / "repo"
    _make_minimal_source(source)
    _copy_bundle_runtime(source)
    history = source / "data/history"
    folder = history / "v20261231_123456"
    folder.mkdir()
    (history / "active.txt").write_text(folder.name)
    (history / "prepared").mkdir()
    (history / "prepared/untrusted.txt").write_text("obsolete")
    base = dict(month="2024-01", reporter="EL", partner="FR", hs6="854232",
                flow="export", revision="HS2022", usd=0., euros=0., kg=1.)
    rows = [base, dict(base, reporter="FR", partner="GR", flow="import", usd=8.),
            dict(base, reporter="DE", partner="FR", flow="import", usd=7.)]
    pq.write_table(pa.Table.from_pylist(rows), folder / "panel_2024-01.parquet")
    bundle = prepare_bundle(source, tmp_path / "bundle", precompute=True)
    meta = refresh_bundle_overview(bundle)
    assert verify_staged_bundle(bundle, require_overview=True) == meta

    # Relocate the complete isolated bundle and exercise cold API cache reuse without repo root.
    relocated = tmp_path / "relocated_bundle"
    bundle.rename(relocated)
    assert verify_staged_bundle(relocated, require_overview=True) == meta

    target = relocated / "data/history"
    prepared = target / "prepared"
    assert not (prepared / "untrusted.txt").exists()
    files = [str(target / folder.name / "panel_2024-01.parquet")]
    from memory_intel.api.prepared_overview import read_overview
    from fastapi.testclient import TestClient
    from memory_intel.api.app import create_app

    assert read_overview(relocated, relocated / "data")
    orig_cursor = HistoryPanel.cursor

    def _forbid_cursor(*_args, **_kwargs):
        raise AssertionError("Cold API overview must reuse prepared cache")

    monkeypatch.setattr(HistoryPanel, "cursor", _forbid_cursor)
    with TestClient(create_app(repo_root=relocated, data_dir=relocated / "data")) as client:
        url = "/api/overview/history?compact=true&leaders_only=true"
        assert client.get(url).json()["kpis"]["total_trade_usd"] == 7
        monkeypatch.setattr(HistoryPanel, "cursor", orig_cursor)
        assert client.get(url + "&counting=declarations").json()["kpis"]["total_trade_usd"] == 15
    pointer = target / "active.txt"
    pointer.write_text("v20270101_000001")
    assert read_overview(relocated, relocated / "data") is None
    pointer.write_text(folder.name)
    (prepared / "overview.json.gz").write_bytes(b"bad")
    assert read_overview(relocated, relocated / "data") is None
    fast = HistoryPanel(prepared=prepared)
    reference = HistoryPanel()
    for mode in ("routes", "declarations"):
        with reference.cursor(files, mode) as a, fast.cursor(files, mode) as b:
            assert b.execute("SELECT count(*) FROM resolved").fetchone() == (3,)
            assert a.execute("SELECT * FROM panel ORDER BY ALL").fetchall() == b.execute(
                "SELECT * FROM panel ORDER BY ALL").fetchall()
            assert b.execute("SELECT sum(usd) FROM panel").fetchone()[0] == (7 if mode == "routes" else 15)
    fast._db.close()
    reference._db.close()
    archive = prepared / "resolved.parquet"
    original = archive.read_bytes()
    archive.write_bytes(b"bad")
    with HistoryPanel(prepared=prepared).cursor(files, "routes") as c:
        assert c.execute("SELECT sum(usd) FROM panel").fetchone()[0] == 7
    archive.write_bytes(original)
    pq.write_table(pa.Table.from_pylist([dict(base, usd=12.)]), files[0])
    with HistoryPanel(prepared=prepared).cursor(files, "routes") as c:
        assert c.execute("SELECT sum(usd) FROM panel").fetchone()[0] == 12


def test_post_extension_scan_allows_package_and_rejects_private_paths(tmp_path):
    import pytest
    from scripts.prepare_cloud_run_bundle import verify_public_paths

    package = tmp_path / "src/memory_intel/backups"
    package.mkdir(parents=True)
    (package / "manager.py").touch()
    verify_public_paths(tmp_path)
    for name in ("backups", "data/backups", "data/raw", "data/asia", ".git"):
        folder = tmp_path / name
        folder.mkdir(parents=True)
        with pytest.raises(RuntimeError, match="Forbidden files"):
            verify_public_paths(tmp_path)
        folder.rmdir()
    for name in (".env", ".env.local", "extension.gpg"):
        path = package / name
        path.touch()
        with pytest.raises(RuntimeError, match="Forbidden files"):
            verify_public_paths(tmp_path)
        path.unlink()
    verify_public_paths(tmp_path)


def test_bundle_financial_reference_is_pinned_and_covers_disclosures(tmp_path, monkeypatch):
    import hashlib
    import json
    import pytest
    from scripts import prepare_cloud_run_bundle as bundle

    source = tmp_path / "source"
    _make_minimal_source(source)
    data = source / "data"
    disclosures = data / "disclosures"
    disclosures.mkdir()
    record = dict(company="Nanya Technology", company_id="TW:2408", period="2026-09-30",
                  metric="Total assets", basis="instant", unit="TWD", currency="TWD",
                  value=300, source="TWSE MOPS", vintage="v", retrieved="2026-11-01",
                  url="https://openapi.twse.com.tw/", source_date="2026-11-01", usd=999)
    (disclosures / "active.json").write_text(json.dumps(dict(
        schema_version=1, data_label="REAL_PARTIAL", records=[record], coverage=[], vintage="v")))
    target = tmp_path / "bundle"
    with pytest.raises(ValueError, match="Missing USD conversions"):
        prepare_bundle(source, target)
    assert not target.exists()
    ref = tmp_path / "rates.json"
    ref.write_text(json.dumps({"TWD": {"2026-09-30": 0.03}}))
    with pytest.raises(ValueError, match="Unapproved"):
        prepare_bundle(source, target, financial_fx=ref)
    monkeypatch.setattr(bundle, "FX_SHA256", hashlib.sha256(ref.read_bytes()).hexdigest())
    prepare_bundle(source, target, financial_fx=ref)
    assert (target / "data/financial_fx.json").read_bytes() == ref.read_bytes()
    assert not (data / "financial_fx.json").exists()
    record.pop("source_date")
    (disclosures / "active.json").write_text(json.dumps(dict(
        schema_version=1, data_label="REAL_PARTIAL", records=[record], coverage=[], vintage="v")))
    with pytest.raises(ValueError, match="lost before USD verification"):
        prepare_bundle(source, tmp_path / "bad", financial_fx=ref)
    prepare_bundle(target, tmp_path / "next")
    assert (tmp_path / "next/data/financial_fx.json").read_bytes() == ref.read_bytes()


def test_bundle_financial_embedded_precedence_and_gaps(tmp_path):
    import json
    import pytest
    source = tmp_path / "source"
    _make_minimal_source(source)
    folder = source / "data/context"
    folder.mkdir()
    (folder / "active.txt").write_text("v20270101_010203")
    path = folder / "v20270101_010203.json"
    row = dict(company="Example", metric="Cash", period="2026-12-31",
               value=10, basis="instant", unit="EUR")
    def write(day):
        path.write_text(json.dumps(dict(financials=[row], financial_fx={"EUR": {day: 1.2}})))
    write("2026-12-24")
    with pytest.raises(ValueError, match="Missing USD conversions"):
        prepare_bundle(source, tmp_path / "bundle")
    write("2026-12-31")
    (source / "financial_fx.json").write_text("unapproved")
    target = prepare_bundle(source, tmp_path / "bundle")
    assert not (target / "financial_fx.json").exists()
    assert not (target / "data/financial_fx.json").exists()
    assert (target / "data/context" / path.name).read_bytes() == path.read_bytes()


def test_overview_cache_validation_detects_missing_corrupt_and_changed_inputs(tmp_path):
    import gzip
    import hashlib
    import json
    import pytest
    from memory_intel.api.prepared_overview import _signature, read_overview, verify_overview

    root = tmp_path / "bundle"
    (root / "src/memory_intel").mkdir(parents=True)
    (root / "src/memory_intel/app.py").write_text("# v1\n", encoding="utf8")
    (root / "config/geography").mkdir(parents=True)
    (root / "config/geography/globe.json").write_text("{}", encoding="utf8")
    (root / "assets/geo").mkdir(parents=True)
    (root / "assets/geo/ne_50m_admin_0_countries.geojson").write_text("{}", encoding="utf8")

    data = root / "data"
    snap = data / "snapshots/snap_1"
    snap.mkdir(parents=True)
    (data / "snapshots/last_good.pointer").write_text("snap_1\n", encoding="utf8")
    (snap / "snapshot_manifest.json").write_text('{"data_label":"REAL_PARTIAL"}', encoding="utf8")

    for name, vintage in (("history", "v20261231_010203"),
                          ("national", "v20261231_040506"),
                          ("cn8", "v20261231_070809_cn")):
        folder = data / name / vintage
        folder.mkdir(parents=True)
        (data / name / "active.txt").write_text(f"{vintage}\n", encoding="ascii")
        (folder / "panel_2024-01.parquet").write_bytes(f"{name}-v1".encode())
        (folder / "manifest.json").write_text(f'{{"vintage":"{vintage}"}}', encoding="utf8")

    prepared = data / "history/prepared"
    prepared.mkdir()
    (prepared / "manifest.json").write_text("{}", encoding="utf8")
    valid_payload = gzip.compress(json.dumps({"kpis": {"total_trade_usd": 1}, "snapshot_meta": {}}).encode())

    def write_cache(body=valid_payload, inputs=None, sha256=None):
        (prepared / "overview.json.gz").write_bytes(body)
        meta = {
            "inputs": _signature(root, data, strict=True) if inputs is None else inputs,
            "sha256": hashlib.sha256(body).hexdigest() if sha256 is None else sha256,
        }
        (prepared / "overview.json").write_text(json.dumps(meta), encoding="utf8")

    write_cache()
    assert verify_overview(root, data)["sha256"] == hashlib.sha256(valid_payload).hexdigest()
    assert read_overview(root, data) == valid_payload

    # Missing metadata or missing payload (including partial cache)
    (prepared / "overview.json").unlink()
    with pytest.raises(ValueError, match="Missing overview cache metadata"):
        verify_overview(root, data)
    assert read_overview(root, data) is None

    write_cache()
    (prepared / "overview.json.gz").unlink()
    with pytest.raises(ValueError, match="Missing overview cache payload"):
        verify_overview(root, data)
    assert read_overview(root, data) is None

    # Corrupt metadata, invalid metadata schema, wrong digest, corrupt gzip, missing required sections
    write_cache()
    (prepared / "overview.json").write_text("{bad", encoding="utf8")
    with pytest.raises(ValueError, match="Corrupt overview cache metadata"):
        verify_overview(root, data)
    (prepared / "overview.json").write_text(json.dumps({"inputs": 123, "sha256": "abc"}), encoding="utf8")
    with pytest.raises(ValueError, match="Invalid overview cache metadata schema"):
        verify_overview(root, data)
    assert read_overview(root, data) is None

    write_cache(sha256="0" * 64)
    with pytest.raises(ValueError, match="digest mismatch"):
        verify_overview(root, data)
    assert read_overview(root, data) is None

    # Digest-matched malformed gzip payloads (non-gzip, truncated EOF, zlib error, missing sections).
    import zlib

    write_cache(body=b"not-gzip")
    with pytest.raises(ValueError, match="Corrupt overview cache payload"):
        verify_overview(root, data)
    assert read_overview(root, data) is None

    truncated_gzip = valid_payload[:-4]
    with pytest.raises(EOFError):
        gzip.decompress(truncated_gzip)
    write_cache(body=truncated_gzip)
    with pytest.raises(ValueError, match="Corrupt overview cache payload"):
        verify_overview(root, data)
    assert read_overview(root, data) is None

    # Construct a gzip member with invalid deflate stream so gzip.decompress raises zlib.error.
    corrupt_zlib_bytes = valid_payload[:10] + b"\x07\x00\x00\x00" + b"\x00" * 8
    with pytest.raises(zlib.error):
        gzip.decompress(corrupt_zlib_bytes)
    write_cache(body=corrupt_zlib_bytes)
    with pytest.raises(ValueError, match="Corrupt overview cache payload"):
        verify_overview(root, data)
    assert read_overview(root, data) is None

    write_cache(body=gzip.compress(json.dumps({"only": "partial"}).encode()))
    with pytest.raises(ValueError, match="missing required sections"):
        verify_overview(root, data)
    assert read_overview(root, data) is None

    # Restore valid cache, then mutate every tracked input category
    write_cache()
    mutations = [
        (data / "snapshots/snap_1/snapshot_manifest.json", '{"data_label":"SYNTHETIC"}'),
        (data / "history/v20261231_010203/panel_2024-01.parquet", b"history-v2"),
        (data / "national/v20261231_040506/panel_2024-01.parquet", b"national-v2"),
        (data / "cn8/v20261231_070809_cn/panel_2024-01.parquet", b"cn8-v2"),
        (data / "cn8/v20261231_070809_cn/manifest.json", '{"vintage":"changed"}'),
        (root / "config/geography/globe.json", '{"changed":true}'),
        (root / "src/memory_intel/app.py", "# v2\n"),
    ]
    for path, new_content in mutations:
        original = path.read_bytes()
        path.write_bytes(new_content.encode() if isinstance(new_content, str) else new_content)
        with pytest.raises(ValueError, match="inputs mismatch"):
            verify_overview(root, data)
        assert read_overview(root, data) is None
        path.write_bytes(original)
        assert verify_overview(root, data)

    # Invalid/missing active vintage pointers (traversal and absent directory)
    cn8_ptr = data / "cn8/active.txt"
    old_cn8 = cn8_ptr.read_text(encoding="ascii")
    for bad in ("../history", "v20990101_000000_cn", ""):
        cn8_ptr.write_text(bad, encoding="ascii")
        with pytest.raises(ValueError):
            verify_overview(root, data)
        assert read_overview(root, data) is None
    cn8_ptr.write_text(old_cn8, encoding="ascii")
    assert verify_overview(root, data)

    # Swap identical basename contents between history and cn8 (must change signature)
    h_panel = data / "history/v20261231_010203/panel_2024-01.parquet"
    c_panel = data / "cn8/v20261231_070809_cn/panel_2024-01.parquet"
    sig_before = _signature(root, data, strict=True)
    h_bytes, c_bytes = h_panel.read_bytes(), c_panel.read_bytes()
    h_panel.write_bytes(c_bytes)
    c_panel.write_bytes(h_bytes)
    assert _signature(root, data, strict=True) != sig_before
    h_panel.write_bytes(h_bytes)
    c_panel.write_bytes(c_bytes)
    write_cache()
    assert verify_overview(root, data)

    # Strict mode rejects missing pointed snapshot manifest and empty snapshot pointer.
    snap_manifest = data / "snapshots/snap_1/snapshot_manifest.json"
    snap_manifest_bytes = snap_manifest.read_bytes()
    snap_manifest.unlink()
    # A vintage manifest cannot substitute for the snapshot builder's manifest.
    snap_manifest.with_name("manifest.json").write_bytes(snap_manifest_bytes)
    with pytest.raises(ValueError, match="Missing active snapshot manifest"):
        verify_overview(root, data)
    assert read_overview(root, data) is None
    snap_manifest.write_bytes(snap_manifest_bytes)
    snap_ptr = data / "snapshots/last_good.pointer"
    snap_ptr_text = snap_ptr.read_text(encoding="utf8")
    snap_ptr.write_text("  \n", encoding="utf8")
    with pytest.raises(ValueError, match="Invalid snapshot pointer"):
        verify_overview(root, data)
    assert read_overview(root, data) is None
    snap_ptr.write_text(snap_ptr_text, encoding="utf8")
    assert verify_overview(root, data)

    # Strict mode rejects empty active shard directories for every active source.
    for name, vintage in (("history", "v20261231_010203"),
                          ("national", "v20261231_040506"),
                          ("cn8", "v20261231_070809_cn")):
        shard = data / name / vintage / "panel_2024-01.parquet"
        shard_bytes = shard.read_bytes()
        shard.unlink()
        with pytest.raises(ValueError, match=f"Empty active {name} vintage directory"):
            verify_overview(root, data)
        assert read_overview(root, data) is None
        shard.write_bytes(shard_bytes)
        assert verify_overview(root, data)

    # Optional sources (national and cn8) may be absent without failing strict mode.
    (data / "national/active.txt").unlink()
    (data / "cn8/active.txt").unlink()
    write_cache()
    assert verify_overview(root, data)
    assert read_overview(root, data) == valid_payload


def test_staged_bundle_checks_overview_validity_after_post_staging_cn8_update(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    import pytest
    import shutil
    from scripts.prepare_cloud_run_bundle import refresh_bundle_overview, verify_prepared_history, verify_staged_bundle

    source = tmp_path / "source"
    _make_minimal_source(source)
    _copy_bundle_runtime(source)
    history = source / "data/history"
    h_ver = history / "v20261231_123456"
    h_ver.mkdir()
    (history / "active.txt").write_text(h_ver.name, encoding="ascii")
    base = dict(month="2024-01", reporter="EL", partner="FR", hs6="854232",
                flow="export", revision="HS2022", usd=0., euros=0., kg=1.)
    pq.write_table(pa.Table.from_pylist([base, dict(base, reporter="FR", partner="GR", flow="import", usd=8.)]),
                   h_ver / "panel_2024-01.parquet")

    cn8 = source / "data/cn8"
    cn_old = cn8 / "v20261231_010203_cn"
    cn_old.mkdir(parents=True)
    (cn8 / "active.txt").write_text(cn_old.name, encoding="ascii")
    (cn_old / "manifest.json").write_text("{}", encoding="utf8")
    pq.write_table(pa.table({"month": ["2024-01"], "reporter": ["FR"], "partner": ["GR"],
                             "flow": ["import"], "cn8": ["85423231"], "usd": [8.], "euros": [8.]}),
                   cn_old / "panel_2024-01.parquet")

    bundle = prepare_bundle(source, tmp_path / "bundle", precompute=True)
    # Before overview is built: optional check passes, required check fails.
    assert verify_staged_bundle(bundle, require_overview=False) is None
    with pytest.raises(ValueError, match="Missing overview cache metadata"):
        verify_staged_bundle(bundle, require_overview=True)

    # Generate overview using the isolated staged bundle itself (not repo).
    meta = refresh_bundle_overview(bundle)
    assert verify_staged_bundle(bundle, require_overview=True) == meta

    # Simulate stage_xx updating cn8 active pointer after prepare_cloud_run_bundle.py ran.
    cn_new = bundle / "data/cn8/v20270102_000000_cn"
    cn_new.mkdir()
    (cn_new / "manifest.json").write_text('{"extension":"xx"}', encoding="utf8")
    pq.write_table(pa.table({"month": ["2024-01"], "reporter": ["FR"], "partner": ["GR"],
                             "flow": ["import"], "cn8": ["854232XX"], "usd": [0.], "euros": [0.]}),
                   cn_new / "panel_2024-01.parquet")
    (bundle / "data/cn8/active.txt").write_text(cn_new.name, encoding="ascii")
    shutil.rmtree(bundle / "data/cn8" / cn_old.name)

    with pytest.raises(ValueError, match="inputs mismatch"):
        verify_staged_bundle(bundle, require_overview=True)

    # Refresh overview after the final staging mutation: now valid again, including after relocation.
    refreshed = refresh_bundle_overview(bundle)
    assert refreshed["inputs"] != meta["inputs"]
    relocated = tmp_path / "relocated_bundle"
    bundle.rename(relocated)
    assert verify_staged_bundle(relocated, require_overview=True) == refreshed

    # Tampering with resolved.parquet fails verify_staged_bundle even when overview.json is present.
    resolved = relocated / "data/history/prepared/resolved.parquet"
    original_bytes = resolved.read_bytes()
    resolved.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="parquet digest mismatch"):
        verify_staged_bundle(relocated, require_overview=True)
    with pytest.raises(ValueError, match="parquet digest mismatch"):
        verify_staged_bundle(relocated, require_overview=False)
    resolved.write_bytes(original_bytes)

    # Empty active national vintage fails verify_prepared_history and verify_staged_bundle.
    nat = relocated / "data/national/v20270102_010203"
    nat.mkdir(parents=True)
    (relocated / "data/national/active.txt").write_text(nat.name, encoding="ascii")
    with pytest.raises(ValueError, match="Empty active national vintage directory"):
        verify_prepared_history(relocated, relocated / "data")
    with pytest.raises(ValueError, match="Empty active national vintage directory"):
        verify_staged_bundle(relocated, require_overview=True)
