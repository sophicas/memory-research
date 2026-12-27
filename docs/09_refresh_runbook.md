# 09 — Refresh, Snapshot, Backup & Recovery Runbook

**Version:** `0.1.0`  
**Status:** Phase 4 Operational Guide  
**Audience:** Maintainer / Operator (Windows 10/11 & Linux)

---

## 1. Overview

Every analytics refresh executes through `RefreshOrchestrator` (`src/memory_intel/orchestration/pipeline.py`) as an auditable **13-step workflow** that protects the serving `last_good` snapshot until verification and backup complete.

No live trade, X API v2, or RSS fetch is executed unless Gate 1 is explicitly approved in `config/app.yaml` (`gate_status.live_ingestion_enabled: true` and `gate_status.gate_1_approved: true`). Until then, use `--synthetic-fixtures` / `build-demo-snapshot` for offline verification — all resulting snapshots carry `data_label: "SYNTHETIC"` and `is_synthetic: true`.

---

## 2. The 13-Step Refresh Workflow

| # | Step Name | Purpose | Failure Behaviour |
|---|---|---|---|
| 1 | `load_config` | Load `config/app.yaml` (retention, thresholds, Gate 1 flags) | Abort; keep `last_good` intact |
| 2 | `check_gate_and_rights` | Enforce Gate 1 guard unless `synthetic_fixtures=True` | Abort; emit `refresh_failed` audit event |
| 3 | `check_disk_cap` | Measure `data/` usage against **10 GB** warning cap (`disk_warning_cap_gb: 10`) | Warn in `job.warnings` & `disk_warning: true` |
| 4 | `backup_before_promote` | Initialize `BackupManager` (validates `backups/` is outside `data/`) | Abort if misconfigured inside `data/` |
| 5 | `fetch_or_load_fixtures` | Fetch from source adapter or load explicit `SYNTHETIC` fixtures | Abort; mark sources `stale` if past grace period |
| 6 | `write_raw_artifacts` | Persist immutable batch payload under `data/raw/batch_<job_id>/` | Abort; keep `last_good` intact |
| 7 | `normalize_observations` | Run `ObservationNormalizer` (all 36 contractual fields & 17 statuses) | Warn on schema-rejected records; continue |
| 8 | `fx_and_derive_indicators` | Run `DerivedIndicatorBuilder` (ECB > BIS FX, no carry-forward, unit-value guards) | Abort; keep `last_good` intact |
| 9 | `run_validation_rules` | Run all 21 validation rules (`VR-01`..`VR-21`) | Record issues & severity counts |
| 10 | `update_quarantine_queue` | Route `error` / `quarantine` issues to `QuarantineQueue` | Record quarantined count |
| 11 | `run_mirror_comparison` | Run strict 8-key `MirrorComparisonEngine` (FOB/CIF strictly separate) | Abort; keep `last_good` intact |
| 12 | `build_snapshot_manifest` | Write immutable `data/snapshots/<snapshot_id>/` + `snapshot_manifest.json` (SHA-256 of every artifact) validated against `schemas/snapshot_manifest.schema.json` | Cleanup staging dir; keep `last_good` intact |
| 13 | `promote_and_audit` | Create automatic pre-promotion zip backup in `backups/`, atomically swap `last_good.pointer` (temp file + `os.replace`), prune old snapshots (> 12), emit `refresh_succeeded` audit event | Abort swap if backup or verify fails |

Live progress is tracked in-memory via `JobRegistry` and persisted as JSON snapshots under `data/audit/refresh_jobs/<job_id>.json`.

---

## 3. Stale Fallback Policy

- **Never overwrite `last_good` on failure.** If any step (1–13) raises an error or is blocked by Gate 1, `data/snapshots/last_good.pointer` remains pointing to the prior verified snapshot.
- **Grace Period:** Configured via `validation_thresholds.stale_lag_grace_days: 15` in `config/app.yaml`.
- If a source fails to refresh and its `last_successful_update` is older than `expected_lag_days + 15` days (or missing), the orchestrator marks its outcome `status: "stale"`, `is_stale: true`.
- Every failed refresh emits a `refresh_failed` event in `data/audit/audit_log.jsonl` preserving `last_good_preserved`, `failed_step`, and `source_outcomes`.

---

## 4. Retention & Disk Limits

Values are locked in `config/app.yaml`:

| Policy | Value | Location / Enforcement |
|---|---|---|
| Raw artifacts retention | `24 months` | `retention.raw_months: 24` (`data/raw/`) |
| Snapshot retention | `last 12` | `retention.snapshots_keep: 12` (`SnapshotBuilder.prune_snapshots`, never deletes active `last_good`) |
| Zip backup retention | `last 5` | `retention.backups_keep: 5` (`BackupManager.rotate_backups`) |
| Disk warning cap | `10 GB` | `retention.disk_warning_cap_gb: 10` (checked in Step 3) |

All retention deletions are recorded in `data/audit/deletions.jsonl` with `reason`, `policy`, and SHA-256 `checksum`, plus a `deletion_recorded` event in `audit_log.jsonl`.

---

## 5. Gate 1 Guards

Default `config/app.yaml`:

```yaml
gate_status:
  live_ingestion_enabled: false
  gate_1_approved: false
```

- Attempting `python scripts/cli.py refresh` without `--synthetic-fixtures` while Gate 1 is closed fails cleanly at Step 2 (`check_gate_and_rights`) and keeps `last_good` unchanged.
- Do **not** enable Gate 1 until rights/licence checks are signed off in `docs/06_rights_decision_log.md`.

---

## 6. CLI Operations (Backup, Restore, Snapshots, Refresh)

Run from repository root with your venv Python (e.g., `.venv\Scripts\python.exe` on Windows or `/home/antigravity/.venv/bin/python` on Linux):

### Build an Offline Synthetic Demo Snapshot
```bash
python scripts/cli.py build-demo-snapshot
```

### Run Refresh (Offline Synthetic Mode)
```bash
python scripts/cli.py refresh --synthetic-fixtures
```

### List Retained Snapshots & `last_good` Pointer
```bash
python scripts/cli.py snapshots
```

### Manual Local Zip Backup (Outside `data/`)
```bash
python scripts/cli.py backup --label pre_upgrade
```
Archives are written to `backups/backup_<timestamp>_<label>.zip`. Secrets (`.env`, `.env.*`, `secrets.json`, `credentials.json`) and temp files (`.tmp`, `.part`, `.lock`) are excluded automatically.

### Safe Restore with Manifest SHA-256 Verification
```bash
python scripts/cli.py restore \
  --archive backups/backup_YYYYMMDD_HHMMSS_manual.zip \
  --target-dir ./restore_check
```
Before extracting any byte, `verify_zip_safety` rejects absolute paths, Windows drive prefixes, `..` traversal (zip-slip), null bytes, and symlink entries. After extraction, every `snapshot_manifest.json` under the target directory is validated against schema and all artifact SHA-256 digests are recomputed.

---

## 7. Audit Log, Overrides & Deletion Log

Stored under `data/audit/` (append-only JSONL):

- **`audit_log.jsonl`** — Every entry carries `event_id`, immutable UTC `timestamp`, `event_type`, `actor`, `entity_id`, `payload`, `prev_hash`, and `entry_hash` (SHA-256 chain from genesis `000...000`). Call `AuditLog.verify_chain()` to detect tampering.
- **`overrides.jsonl`** — Reversible manual overrides recorded via `OverrideManager`. Reverting an override appends a `revert` entry referencing `reverts_override_id` without deleting history.
- **`deletions.jsonl`** — Logical and retention deletions recorded via `DeletionLog` with `reason`, `policy`, and `checksum`.

---

## 8. Troubleshooting

| Symptom | Likely Cause | Action |
|---|---|---|
| `Gate 1 guard blocked live refresh` | `gate_1_approved` is `false` | Use `--synthetic-fixtures` for offline tests or complete Gate 1 sign-off first. |
| `backups_dir must be outside data_dir` | Backup path placed inside `data/` | Point `backups_dir` to repository-root `backups/` (outside `data/`). |
| `SHA-256 mismatch for <file>` | Corrupted or tampered snapshot artifact | Do not promote; restore latest verified zip from `backups/`. |
| `Path traversal rejected` / `Zip entry escapes target directory` | Malicious/malformed manifest or zip archive | Reject archive/snapshot and investigate source. |
| `data/ usage reached/exceeded disk warning cap` | Accumulated raw vintages or exports | Run retention pruning, verify backups, and review `data/raw/` (> 24 months). |
| `AuditLog.verify_chain()` returns `False` | Manual edit or truncation of `audit_log.jsonl` | Compare against latest backup in `backups/` and record incident. |
