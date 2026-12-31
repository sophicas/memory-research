"""Phase 4 tests: audit chain, overrides, deletions, snapshots, 13-step orchestrator, backups & CLI."""

from __future__ import annotations

import asyncio
import json
import stat
import subprocess
import sys
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from memory_intel.audit import GENESIS_HASH, AuditError, AuditLog, DeletionLog, OverrideManager
from memory_intel.backups import BackupError, BackupManager
from memory_intel.orchestration import (
    REFRESH_STEPS,
    RefreshOrchestrator,
    is_source_stale,
)
from memory_intel.snapshots import SnapshotBuilder, SnapshotError
from memory_intel.storage.base import StorageError
from memory_intel.storage.duckdb_backend import DuckDBStorageBackend

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_audit_log_hash_chain_and_tamper_detection(tmp_path: Path) -> None:
    log_path = tmp_path / "audit_log.jsonl"
    audit = AuditLog(log_path)

    e1 = audit.append(
        event_type="snapshot_built",
        actor="system",
        entity_id="snap_20260101_000001_a",
        payload={"rows": 10},
    )
    e2 = audit.append(
        event_type="snapshot_promoted",
        actor="operator",
        entity_id="snap_20260101_000001_a",
        payload={"previous": None},
    )

    assert e1["prev_hash"] == GENESIS_HASH
    assert e2["prev_hash"] == e1["entry_hash"]
    ok, errors = audit.verify_chain()
    assert ok is True
    assert errors == []

    # Tamper with payload of first line and confirm chain verification catches it.
    lines = log_path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[0])
    tampered["payload"]["rows"] = 999
    lines[0] = json.dumps(tampered, sort_keys=True, separators=(",", ":"))
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    ok_after, errors_after = audit.verify_chain()
    assert ok_after is False
    assert any("entry_hash mismatch" in err for err in errors_after)


def test_reversible_overrides_preserve_history(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "audit_log.jsonl")
    overrides = OverrideManager(tmp_path / "overrides.jsonl", audit_log=audit)

    ovr = overrides.record_override(
        entity_id="obs_001",
        field_name="quality_status",
        previous_value="pending_review",
        new_value="observed_positive",
        reason="Verified against official customs bulletin",
        actor="maintainer",
    )
    assert len(overrides.active_overrides(entity_id="obs_001")) == 1

    rev = overrides.revert_override(
        override_id=ovr["override_id"],
        reason="Bulletin revised later",
        actor="maintainer",
    )
    assert rev["restored_value"] == "pending_review"
    assert overrides.active_overrides(entity_id="obs_001") == []
    # History is append-only: both apply and revert entries remain.
    history = overrides.history(entity_id="obs_001")
    assert len(history) == 2
    assert [h["action"] for h in history] == ["apply", "revert"]

    with pytest.raises(AuditError, match="already been reverted"):
        overrides.revert_override(
            override_id=ovr["override_id"],
            reason="Duplicate revert",
            actor="maintainer",
        )

    assert len(audit.read_events(event_type="override_applied")) == 1
    assert len(audit.read_events(event_type="override_reverted")) == 1
    assert audit.verify_chain()[0] is True


def test_deletion_log_records_policy_and_checksum(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "audit_log.jsonl")
    deletions = DeletionLog(tmp_path / "deletions.jsonl", audit_log=audit)

    entry = deletions.record_deletion(
        entity_id="snap_20250101_000000_old",
        entity_type="snapshot",
        reason="Exceeded keep=12",
        policy="snapshots_keep=12",
        checksum="a" * 64,
        actor="system",
    )
    assert entry["policy"] == "snapshots_keep=12"
    listed = deletions.list_deletions(entity_type="snapshot")
    assert len(listed) == 1
    assert listed[0]["checksum"] == "a" * 64
    assert len(audit.read_events(event_type="deletion_recorded")) == 1


def test_snapshot_manifest_sha256_schema_and_tamper_detection(tmp_path: Path) -> None:
    snaps_dir = tmp_path / "snapshots"
    builder = SnapshotBuilder(snaps_dir)
    backend = DuckDBStorageBackend(":memory:")
    try:
        backend.write_table(
            "fx_rates",
            [
                {
                    "currency": "EUR",
                    "period_key": "2025-11",
                    "frequency": "M",
                    "usd_per_native": 1.085,
                    "fx_source": "ECB",
                    "publication_date": "2025-12-05",
                    "vintage_id": "v_synth",
                    "is_synthetic": True,
                    "notes": "[SYNTHETIC] test",
                }
            ],
        )
        manifest = builder.build_snapshot(
            backend=backend,
            snapshot_id="snap_20260115_120000_demo",
            source_vintages={"fx_ecb": "v_synth"},
            coverage_summary={"periods": ["2025-11"]},
            data_label="SYNTHETIC",
            is_synthetic=True,
            validation_summary={"total_issues": 0},
        )
    finally:
        backend.close()

    assert manifest["data_label"] == "SYNTHETIC"
    assert manifest["is_synthetic"] is True
    assert "fx_rates.parquet" in manifest["file_sha256s"]
    builder.validate_manifest(manifest)

    snap_dir = snaps_dir / manifest["snapshot_id"]
    verified = builder.verify_snapshot(snap_dir)
    assert verified["snapshot_id"] == manifest["snapshot_id"]

    # Corrupt artifact bytes and ensure SHA-256 verification fails.
    pq_file = snap_dir / "fx_rates.parquet"
    pq_file.write_bytes(pq_file.read_bytes() + b"tampered")
    with pytest.raises(SnapshotError, match="SHA-256 mismatch"):
        builder.verify_snapshot(snap_dir)


def test_snapshot_and_duckdb_reject_path_traversal(tmp_path: Path) -> None:
    snaps_dir = tmp_path / "snapshots"
    snap_dir = snaps_dir / "snap_20260115_120001_bad"
    snap_dir.mkdir(parents=True)

    # Create a manifest referencing a parent-escaping relative path.
    bad_manifest = {
        "snapshot_id": "snap_20260115_120001_bad",
        "created_ts": "2026-01-15T12:00:01Z",
        "is_last_good": False,
        "software_version": "0.1.0",
        "schema_version": "1.0.0",
        "methodology_version": "0.1.0",
        "calculation_version": "0.1.0",
        "taxonomy_version": "1.0.0",
        "geo_map_version": "1.0.0",
        "source_vintages": {},
        "row_counts": {},
        "coverage_summary": {},
        "stale_sources": [],
        "warnings": [],
        "file_sha256s": {"../escape.txt": "0" * 64},
    }
    (snap_dir / "snapshot_manifest.json").write_text(json.dumps(bad_manifest), encoding="utf-8")

    builder = SnapshotBuilder(snaps_dir)
    with pytest.raises(SnapshotError, match="Path traversal rejected"):
        builder.verify_snapshot(snap_dir)

    # DuckDBStorageBackend.load_snapshot must also reject path traversal.
    storage_meta = {
        "created_ts_utc": "2026-01-15T12:00:01Z",
        "backend": "duckdb_parquet",
        "row_counts": {},
        "file_sha256s": {"../escape.parquet": "0" * 64},
    }
    (snap_dir / "storage_metadata.json").write_text(json.dumps(storage_meta), encoding="utf-8")
    backend = DuckDBStorageBackend(":memory:")
    try:
        with pytest.raises(StorageError, match="Unsafe snapshot file path rejected"):
            backend.load_snapshot(snap_dir)
    finally:
        backend.close()


def test_backup_rotation_keep_5_and_zip_slip_rejection(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    backups_dir = tmp_path / "backups"
    (data_dir / "audit").mkdir(parents=True)
    (data_dir / "audit" / "sample.txt").write_text("hello", encoding="utf-8")
    # Secret files must never be included in backups.
    (data_dir / ".env").write_text("API_KEY=DO_NOT_ARCHIVE", encoding="utf-8")

    # Backups directory inside data_dir must be rejected.
    with pytest.raises(BackupError, match="must be outside data_dir"):
        BackupManager(data_dir, data_dir / "backups")

    audit = AuditLog(data_dir / "audit" / "audit_log.jsonl")
    deletions = DeletionLog(data_dir / "audit" / "deletions.jsonl", audit_log=audit)
    mgr = BackupManager(data_dir, backups_dir, keep=5, audit_log=audit, deletion_log=deletions)

    created = [mgr.create_backup(label=f"run{i}") for i in range(7)]
    remaining = mgr.list_backups()
    assert len(remaining) == 5
    assert remaining[0] == created[-1]
    assert len(deletions.list_deletions(entity_type="backup_archive")) == 2

    with zipfile.ZipFile(remaining[0], "r") as zf:
        assert ".env" not in zf.namelist()

    # Craft a malicious zip-slip archive and confirm restore refuses it.
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../../pwned.txt", "bad")

    restore_dir = tmp_path / "restore_target"
    with pytest.raises(BackupError, match="Path traversal entry rejected"):
        mgr.restore_backup(evil_zip, restore_dir)
    assert not (tmp_path / "pwned.txt").exists()

    # Craft a symlink zip entry and confirm restore refuses it.
    sym_zip = tmp_path / "symlink.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        info = zipfile.ZipInfo("evil_link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(info, "/etc/passwd")

    with pytest.raises(BackupError, match="Symlink entry rejected"):
        mgr.restore_backup(sym_zip, restore_dir)


def test_13_step_async_orchestrator_stale_fallback_and_restore_roundtrip(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    backups_dir = tmp_path / "backups"
    orchestrator = RefreshOrchestrator(data_dir=data_dir, backups_dir=backups_dir)

    # First run: synthetic demo build succeeds across all 13 steps.
    job1 = asyncio.run(orchestrator.run_refresh_async(synthetic_fixtures=True, actor="tester"))
    assert job1.status == "succeeded"
    assert job1.is_synthetic is True
    assert job1.progress_pct == 100.0
    assert len(job1.steps) == 13
    assert [s.name for s in job1.steps] == list(REFRESH_STEPS)
    assert all(s.status == "succeeded" for s in job1.steps)
    assert job1.snapshot_id is not None
    assert job1.last_good_snapshot_id == job1.snapshot_id
    assert job1.backup_path is not None and Path(job1.backup_path).is_file()

    # Persisted JSON status snapshot exists.
    status_file = data_dir / "audit" / "refresh_jobs" / f"{job1.job_id}.json"
    assert status_file.is_file()
    status_json = json.loads(status_file.read_text(encoding="utf-8"))
    assert status_json["status"] == "succeeded"

    first_last_good = job1.last_good_snapshot_id

    # Exercise a closed gate independently of the deployed defaults.
    import yaml
    config = yaml.safe_load(orchestrator.config_path.read_text(encoding="utf8"))
    config["gate_status"].update(gate_1_approved=False, live_ingestion_enabled=False)
    orchestrator.config_path = tmp_path / "closed.yaml"
    orchestrator.config_path.write_text(yaml.safe_dump(config), encoding="utf8")
    old_ts = (datetime.now(UTC) - timedelta(days=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    job_blocked = orchestrator.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census"],
        last_success_by_source={"trade_us_census": old_ts},
        actor="tester",
    )
    assert job_blocked.status == "failed"
    assert "Gate 1" in (job_blocked.error_details or "")
    assert job_blocked.last_good_snapshot_id == first_last_good
    assert job_blocked.source_outcomes["trade_us_census"]["status"] == "stale"
    assert job_blocked.source_outcomes["trade_us_census"]["is_stale"] is True

    # Failure mid-pipeline preserves last_good pointer untouched.
    job_fail = orchestrator.run_refresh(
        synthetic_fixtures=True,
        sources=["synth_trade_a"],
        last_success_by_source={"synth_trade_a": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")},
        inject_failure_at_step=12,
        actor="tester",
    )
    assert job_fail.status == "failed"
    assert job_fail.last_good_snapshot_id == first_last_good
    assert job_fail.source_outcomes["synth_trade_a"]["is_stale"] is False

    # Confirm second successful run creates a pre-promotion backup containing the first snapshot.
    job2 = orchestrator.run_refresh(synthetic_fixtures=True, actor="tester")
    assert job2.status == "succeeded"
    assert job2.backup_path is not None
    restore_target = tmp_path / "restored_data"
    mgr = BackupManager(data_dir, backups_dir)
    restore_result = mgr.restore_backup(job2.backup_path, restore_target, verify_manifests=True)
    assert restore_result["status"] == "restored_verified"
    assert first_last_good in restore_result["verified_snapshots"]

    # Audit log chain stays valid across all runs.
    audit = AuditLog(data_dir / "audit" / "audit_log.jsonl")
    assert audit.verify_chain()[0] is True


def test_is_source_stale_respects_grace_days() -> None:
    now = datetime(2026, 2, 1, 0, 0, 0, tzinfo=UTC)
    within = (now - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
    beyond = (now - timedelta(days=16)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert is_source_stale(within, grace_days=15, now=now) is False
    assert is_source_stale(beyond, grace_days=15, now=now) is True
    assert is_source_stale(None, grace_days=15, now=now) is True


def test_cli_demo_snapshot_backup_and_restore(tmp_path: Path) -> None:
    data_dir = tmp_path / "cli_data"
    backups_dir = tmp_path / "cli_backups"
    restore_dir = tmp_path / "cli_restore"
    cli = str(REPO_ROOT / "scripts" / "cli.py")

    r_demo = subprocess.run(
        [
            sys.executable,
            cli,
            "build-demo-snapshot",
            "--data-dir",
            str(data_dir),
            "--backups-dir",
            str(backups_dir),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    demo_out = json.loads(r_demo.stdout)
    assert demo_out["status"] == "succeeded"
    assert demo_out["is_synthetic"] is True

    r_snaps = subprocess.run(
        [sys.executable, cli, "snapshots", "--data-dir", str(data_dir)],
        capture_output=True,
        text=True,
        check=True,
    )
    snaps_out = json.loads(r_snaps.stdout)
    assert snaps_out["last_good"] == demo_out["snapshot_id"]

    r_bkp = subprocess.run(
        [
            sys.executable,
            cli,
            "backup",
            "--label",
            "cli_test",
            "--data-dir",
            str(data_dir),
            "--backups-dir",
            str(backups_dir),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    bkp_out = json.loads(r_bkp.stdout)
    archive = bkp_out["archive"]
    assert Path(archive).is_file()

    r_res = subprocess.run(
        [
            sys.executable,
            cli,
            "restore",
            "--archive",
            archive,
            "--target-dir",
            str(restore_dir),
            "--data-dir",
            str(data_dir),
            "--backups-dir",
            str(backups_dir),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    res_out = json.loads(r_res.stdout)
    assert res_out["status"] == "restored_verified"
    assert demo_out["snapshot_id"] in res_out["verified_snapshots"]
