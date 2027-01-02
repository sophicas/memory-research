import hashlib

import duckdb
import pytest

from scripts.verify_national_release import conflict_digest, validate_revisions, verify_staged_caches


def test_only_additive_national_release():
    report = {"panel": {"unchanged": 75390, "added": 237458},
              "detail": {"unchanged": 138259, "added": 1}}
    validate_revisions(report)
    for reason in ("removed", "revised", "conversion_changed", "basis_changed"):
        with pytest.raises(ValueError):
            validate_revisions({**report, "detail": {**report["detail"], reason: 1}})
    with pytest.raises(ValueError):
        validate_revisions({**report, "panel": {"unchanged": 75390, "added": 1}})


def test_release_conflict_digest_requires_comparable_bilateral_evidence():
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE keyed AS SELECT * FROM (VALUES
          ('JP','FR','export','2019-01','854232',0,'trade_jp_estat','FOB','HS2017','unspecified'),
          ('FR','JP','import','2019-01','854232',100,'trade_eurostat_comext','CIF','HS2017','unspecified')
        ) AS t(r,p,flow,month,hs6,usd,source_id,valuation,revision,re_export_flag)""")
        expected = b"JP|FR|2019-01|HS2017|trade_jp_estat|trade_eurostat_comext|FOB|CIF|100.00"
        assert conflict_digest(db) == (1, hashlib.sha256(expected).hexdigest())
        db.execute("UPDATE keyed SET usd=101 WHERE r='FR'")
        assert conflict_digest(db)[1] != hashlib.sha256(expected).hexdigest()
        db.execute("UPDATE keyed SET revision='HS2012' WHERE r='FR'")
        assert conflict_digest(db)[0] == 0


def _copy_runtime(repo, source):
    import shutil

    ignore = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache")
    for rel in ("src/memory_intel", "config", "assets/geo"):
        dest = source / rel
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(repo / rel, dest, ignore=ignore)


def test_verify_staged_caches_checks_bundle_prepared_history_and_overview(tmp_path):
    from pathlib import Path
    import pyarrow as pa
    import pyarrow.parquet as pq
    from scripts.prepare_cloud_run_bundle import prepare_bundle, refresh_bundle_overview

    repo = Path(__file__).resolve().parents[1]
    source = tmp_path / "source"
    _copy_runtime(repo, source)
    snap = source / "data/snapshots/snap_1"
    snap.mkdir(parents=True)
    (source / "data/snapshots/last_good.pointer").write_text("snap_1\n", encoding="utf8")
    (snap / "snapshot_manifest.json").write_text('{"data_label":"SYNTHETIC"}', encoding="utf8")
    hist = source / "data/history/v20261231_123456"
    hist.mkdir(parents=True)
    (source / "data/history/active.txt").write_text(hist.name, encoding="ascii")
    row = dict(month="2024-01", reporter="EL", partner="FR", hs6="854232",
               flow="export", revision="HS2022", usd=5., euros=5., kg=1.)
    pq.write_table(pa.Table.from_pylist([row]), hist / "panel_2024-01.parquet")

    bundle = prepare_bundle(source, tmp_path / "bundle", precompute=True)
    # Non-bundle data dir without src/memory_intel skips overview check when bundle_root is omitted.
    non_bundle = tmp_path / "non_bundle_data"
    (non_bundle / "history").mkdir(parents=True)
    assert verify_staged_caches(non_bundle) is None

    # Isolated bundle checks both prepared history and overview cache.
    with pytest.raises(ValueError, match="Missing overview cache metadata"):
        verify_staged_caches(bundle / "data")

    meta = refresh_bundle_overview(bundle)
    relocated = tmp_path / "relocated_bundle"
    bundle.rename(relocated)
    assert verify_staged_caches(relocated / "data") == meta

    # Missing pointed snapshot manifest fails strict verification.
    snap_manifest = relocated / "data/snapshots/snap_1/snapshot_manifest.json"
    saved_manifest = snap_manifest.read_text(encoding="utf8")
    snap_manifest.unlink()
    with pytest.raises(ValueError, match="Missing active snapshot manifest"):
        verify_staged_caches(relocated / "data")
    snap_manifest.write_text(saved_manifest, encoding="utf8")

    # Stale overview cache fails verification.
    (relocated / "data/history/v20261231_123456/manifest.json").write_text('{"changed":true}', encoding="utf8")
    with pytest.raises(ValueError, match="inputs mismatch"):
        verify_staged_caches(relocated / "data")
    (relocated / "data/history/v20261231_123456/manifest.json").unlink()
    assert verify_staged_caches(relocated / "data") == meta

    # Tampered resolved.parquet fails verification before serving or releasing.
    resolved = relocated / "data/history/prepared/resolved.parquet"
    resolved.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="parquet digest mismatch"):
        verify_staged_caches(relocated / "data")


def test_verify_national_release_direct_launch_without_pythonpath(tmp_path):
    import json
    import os
    from pathlib import Path
    import subprocess
    import sys
    import pyarrow as pa
    import pyarrow.parquet as pq
    from scripts.prepare_cloud_run_bundle import prepare_bundle, refresh_bundle_overview

    repo = Path(__file__).resolve().parents[1]
    script = repo / "scripts/verify_national_release.py"
    source = tmp_path / "source"
    _copy_runtime(repo, source)
    snap = source / "data/snapshots/snap_1"
    snap.mkdir(parents=True)
    (source / "data/snapshots/last_good.pointer").write_text("snap_1\n", encoding="utf8")
    (snap / "snapshot_manifest.json").write_text('{"data_label":"SYNTHETIC"}', encoding="utf8")
    hist = source / "data/history/v20261231_123456"
    hist.mkdir(parents=True)
    (source / "data/history/active.txt").write_text(hist.name, encoding="ascii")
    row = dict(month="2024-01", reporter="EL", partner="FR", hs6="854232",
               flow="export", revision="HS2022", usd=5., euros=5., kg=1.)
    pq.write_table(pa.Table.from_pylist([row]), hist / "panel_2024-01.parquet")

    bundle = prepare_bundle(source, tmp_path / "bundle", precompute=True)
    meta = refresh_bundle_overview(bundle)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}

    # Direct script invocation with missing args must not fail on imports.
    cli = subprocess.run([sys.executable, str(script)], cwd=elsewhere, env=env,
                         capture_output=True, text=True, check=False)
    assert "ModuleNotFoundError" not in cli.stderr
    assert "IndexError" in cli.stderr

    # Executing the script module from an unrelated cwd without PYTHONPATH resolves scripts.* imports.
    probe = (
        "import json, runpy, sys\n"
        "from pathlib import Path\n"
        "ns = runpy.run_path(sys.argv[1], run_name='verify_probe')\n"
        "print(json.dumps(ns['verify_staged_caches'](Path(sys.argv[2]))))\n"
    )
    ok = subprocess.run([sys.executable, "-c", probe, str(script), str(bundle / "data")],
                        cwd=elsewhere, env=env, capture_output=True, text=True, check=True)
    assert json.loads(ok.stdout) == meta

    (bundle / "data/history/prepared/overview.json").unlink()
    bad = subprocess.run([sys.executable, "-c", probe, str(script), str(bundle / "data")],
                         cwd=elsewhere, env=env, capture_output=True, text=True, check=False)
    assert bad.returncode != 0
    assert "Missing overview cache metadata" in bad.stderr
