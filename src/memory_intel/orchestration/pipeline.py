"""13-step async per-source refresh orchestrator with progress tracking and stale fallback."""

from __future__ import annotations

import asyncio
import csv
import json
import threading
import uuid
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from memory_intel.audit.log import AuditLog, DeletionLog
from memory_intel.backups.manager import BackupManager
from memory_intel.derived import DerivedIndicatorBuilder
from memory_intel.mirror import MirrorComparisonEngine
from memory_intel.normalization import ObservationNormalizer
from memory_intel.snapshots.builder import SnapshotBuilder
from memory_intel.storage.duckdb_backend import DuckDBStorageBackend
from memory_intel.validation import QuarantineQueue, ValidationEngine, ValidationThresholds

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent

REFRESH_STEPS: tuple[str, ...] = (
    "load_config",
    "check_gate_and_rights",
    "check_disk_cap",
    "backup_before_promote",
    "fetch_or_load_fixtures",
    "write_raw_artifacts",
    "normalize_observations",
    "fx_and_derive_indicators",
    "run_validation_rules",
    "update_quarantine_queue",
    "run_mirror_comparison",
    "build_snapshot_manifest",
    "promote_and_audit",
)


class RefreshError(RuntimeError):
    """Raised when a refresh workflow fails or is blocked by Gate 1."""


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _utc_iso(dt: datetime | None = None) -> str:
    return (dt or _utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    normalized = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def is_source_stale(
    last_successful_update: str | None,
    *,
    expected_lag_days: int = 0,
    grace_days: int = 15,
    now: datetime | None = None,
) -> bool:
    """Return True if a source has exceeded ``expected_lag_days + grace_days``."""
    if last_successful_update is None:
        return True
    last_dt = _parse_iso_utc(last_successful_update)
    if last_dt is None:
        return True
    current = now or _utc_now()
    age_days = (current - last_dt).total_seconds() / 86400.0
    return age_days > float(expected_lag_days + grace_days)


def _directory_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _load_app_config(config_path: Path) -> dict[str, Any]:
    if not config_path.is_file():
        raise RefreshError(f"Missing app configuration: {config_path}")
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise RefreshError(f"Invalid app configuration structure: {config_path}")
    return data


def _load_synthetic_fx_csv(fx_csv_path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with fx_csv_path.open("r", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for raw in reader:
            val_str = raw.get("usd_per_native")
            rows.append(
                {
                    "currency": raw["currency"],
                    "period_key": raw["period_key"],
                    "frequency": raw["frequency"],
                    "usd_per_native": float(val_str) if val_str not in (None, "") else None,
                    "fx_source": raw.get("fx_source") or "SYNTHETIC",
                    "publication_date": raw.get("publication_date"),
                    "vintage_id": raw.get("vintage_id") or "v_synth_fx",
                    "is_synthetic": str(raw.get("is_synthetic", "true")).lower() == "true",
                    "notes": raw.get("notes") or "[SYNTHETIC] Fixture FX rate",
                }
            )
    return rows


@dataclass
class StepProgress:
    """Status entry for one of the 13 refresh steps."""

    index: int
    name: str
    status: str = "pending"
    started_at: str | None = None
    finished_at: str | None = None
    message: str | None = None


@dataclass
class JobStatus:
    """Serializable progress snapshot for a refresh job."""

    job_id: str
    status: str = "queued"
    current_step_index: int = 0
    current_step_name: str = ""
    progress_pct: float = 0.0
    started_at: str | None = None
    finished_at: str | None = None
    is_synthetic: bool = False
    snapshot_id: str | None = None
    last_good_snapshot_id: str | None = None
    backup_path: str | None = None
    disk_usage_bytes: int = 0
    disk_warning: bool = False
    source_outcomes: dict[str, dict[str, Any]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    error_details: str | None = None
    steps: list[StepProgress] = field(
        default_factory=lambda: [
            StepProgress(index=idx, name=name) for idx, name in enumerate(REFRESH_STEPS, start=1)
        ]
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class JobRegistry:
    """Thread-safe in-memory refresh job registry with JSON status snapshot persistence."""

    def __init__(self, status_dir: str | Path | None = None) -> None:
        self.status_dir = Path(status_dir) if status_dir is not None else None
        self._jobs: dict[str, JobStatus] = {}
        self._lock = threading.Lock()

    def register(self, job: JobStatus) -> None:
        with self._lock:
            self._jobs[job.job_id] = job
            self._persist(job)

    def update(self, job: JobStatus) -> None:
        with self._lock:
            self._jobs[job.job_id] = job
            self._persist(job)

    def get(self, job_id: str) -> JobStatus | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list_jobs(self) -> list[JobStatus]:
        with self._lock:
            return list(self._jobs.values())

    def _persist(self, job: JobStatus) -> None:
        if self.status_dir is None:
            return
        self.status_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.status_dir / f"{job.job_id}.json"
        out_path.write_text(json.dumps(job.to_dict(), indent=2, sort_keys=True), encoding="utf-8")


class RefreshOrchestrator:
    """Executes the 13-step refresh workflow with stale fallback to ``last_good``."""

    def __init__(
        self,
        *,
        data_dir: str | Path | None = None,
        backups_dir: str | Path | None = None,
        config_path: str | Path | None = None,
        fixtures_dir: str | Path | None = None,
        job_registry: JobRegistry | None = None,
    ) -> None:
        self.config_path = Path(config_path) if config_path else REPO_ROOT / "config" / "app.yaml"
        self.data_dir = Path(data_dir) if data_dir else REPO_ROOT / "data"
        self.backups_dir = Path(backups_dir) if backups_dir else REPO_ROOT / "backups"
        self.fixtures_dir = Path(fixtures_dir) if fixtures_dir else REPO_ROOT / "tests" / "fixtures"

        self.audit_dir = self.data_dir / "audit"
        self.snapshots_dir = self.data_dir / "snapshots"
        self.raw_dir = self.data_dir / "raw"

        self.audit_log = AuditLog(self.audit_dir / "audit_log.jsonl")
        self.deletion_log = DeletionLog(self.audit_dir / "deletions.jsonl", audit_log=self.audit_log)
        self.job_registry = job_registry or JobRegistry(self.audit_dir / "refresh_jobs")

    def _mark_step_start(self, job: JobStatus, step_idx: int) -> StepProgress:
        step = job.steps[step_idx - 1]
        step.status = "running"
        step.started_at = _utc_iso()
        job.current_step_index = step_idx
        job.current_step_name = step.name
        self.job_registry.update(job)
        return step

    def _mark_step_done(
        self,
        job: JobStatus,
        step_idx: int,
        *,
        status: str = "succeeded",
        message: str | None = None,
    ) -> None:
        step = job.steps[step_idx - 1]
        step.status = status
        step.finished_at = _utc_iso()
        step.message = message
        job.progress_pct = round((step_idx / len(REFRESH_STEPS)) * 100.0, 1)
        self.job_registry.update(job)

    def _record_stale_fallback(
        self,
        job: JobStatus,
        *,
        error: Exception | str,
        sources: Sequence[str],
        last_success_by_source: dict[str, str] | None,
        grace_days: int,
        snapshot_builder: SnapshotBuilder,
        actor: str,
    ) -> None:
        job.status = "failed"
        job.error_details = str(error)
        job.finished_at = _utc_iso()
        job.last_good_snapshot_id = snapshot_builder.get_last_good_id()
        now = _utc_now()
        last_map = last_success_by_source or {}

        for src_id in sources:
            last_ts = last_map.get(src_id)
            stale = is_source_stale(last_ts, grace_days=grace_days, now=now)
            job.source_outcomes[src_id] = {
                "status": "stale" if stale else "failed",
                "is_stale": stale,
                "last_successful_update": last_ts,
                "error": str(error),
            }

        self.job_registry.update(job)
        self.audit_log.append(
            event_type="refresh_failed",
            actor=actor,
            entity_id=job.job_id,
            payload={
                "error": str(error),
                "last_good_preserved": job.last_good_snapshot_id,
                "failed_step": job.current_step_name,
                "sources": list(sources),
                "source_outcomes": job.source_outcomes,
            },
        )

    def run_refresh(
        self,
        *,
        synthetic_fixtures: bool = False,
        sources: Sequence[str] | None = None,
        last_success_by_source: dict[str, str] | None = None,
        source_fetcher: Callable[[str], dict[str, Any]] | None = None,
        actor: str = "operator",
        job_id: str | None = None,
        inject_failure_at_step: int | None = None,
        allow_fx_only: bool = False,
    ) -> JobStatus:
        """Execute the 13-step refresh workflow synchronously."""
        jid = job_id or f"job_{uuid.uuid4().hex[:12]}"
        job = JobStatus(
            job_id=jid,
            status="running",
            started_at=_utc_iso(),
            is_synthetic=bool(synthetic_fixtures),
        )
        self.job_registry.register(job)

        target_sources = list(sources) if sources else (["synth_trade_a", "synth_trade_b"] if synthetic_fixtures else [])
        required_trade_sources: list[str] = []
        if not allow_fx_only:
            required_trade_sources = [s for s in target_sources if not s.startswith("fx_")]
        submitted_by_source: dict[str, int] = {}
        accepted_by_source: dict[str, int] = {}
        rejected_by_source: dict[str, int] = {}
        grace_days = 15
        snapshots_keep = 12
        backups_keep = 5
        disk_cap_gb = 10.0

        # SnapshotBuilder initialized early with defaults so stale fallback always has pointer access.
        snapshot_builder = SnapshotBuilder(
            self.snapshots_dir,
            keep=snapshots_keep,
            audit_log=self.audit_log,
            deletion_log=self.deletion_log,
        )
        job.last_good_snapshot_id = snapshot_builder.get_last_good_id()
        backend: DuckDBStorageBackend | None = None

        try:
            # Step 1: load_config
            self._mark_step_start(job, 1)
            if inject_failure_at_step == 1:
                raise RefreshError("Injected failure at step 1 (load_config)")
            cfg = _load_app_config(self.config_path)
            retention_cfg = cfg.get("retention", {})
            thresholds_cfg = cfg.get("validation_thresholds", {})
            snapshots_keep = int(retention_cfg.get("snapshots_keep", 12))
            backups_keep = int(retention_cfg.get("backups_keep", 5))
            disk_cap_gb = float(retention_cfg.get("disk_warning_cap_gb", 10.0))
            grace_days = int(thresholds_cfg.get("stale_lag_grace_days", 15))
            auto_backup = bool(retention_cfg.get("auto_backup_before_promotion", True))
            snapshot_builder.keep = snapshots_keep
            self._mark_step_done(job, 1, message=f"Loaded {self.config_path.name}")

        # Step 2: check_gate_and_rights (A02: literal boolean check for both flags)
            self._mark_step_start(job, 2)
            if inject_failure_at_step == 2:
                raise RefreshError("Injected failure at step 2 (check_gate_and_rights)")
            if not synthetic_fixtures:
                from memory_intel.ingestion.base import check_global_gate

                check_global_gate(cfg, source_id="refresh")
            self._mark_step_done(
                job,
                2,
                message="Synthetic fixture mode authorized" if synthetic_fixtures else "Gate 1 approved",
            )

            # Step 3: check_disk_cap
            self._mark_step_start(job, 3)
            if inject_failure_at_step == 3:
                raise RefreshError("Injected failure at step 3 (check_disk_cap)")
            usage_bytes = _directory_size_bytes(self.data_dir)
            cap_bytes = int(disk_cap_gb * (1024**3))
            job.disk_usage_bytes = usage_bytes
            if usage_bytes >= cap_bytes:
                job.disk_warning = True
                warn_msg = (
                    f"data/ usage ({usage_bytes / (1024**3):.2f} GB) reached/exceeded "
                    f"disk warning cap ({disk_cap_gb:.1f} GB)."
                )
                job.warnings.append(warn_msg)
            self._mark_step_done(job, 3, message=f"data_bytes={usage_bytes}")

            # Step 4: backup_before_promote (prepare BackupManager & verify boundary)
            self._mark_step_start(job, 4)
            if inject_failure_at_step == 4:
                raise RefreshError("Injected failure at step 4 (backup_before_promote)")
            backup_manager = BackupManager(
                self.data_dir,
                self.backups_dir,
                keep=backups_keep,
                audit_log=self.audit_log,
                deletion_log=self.deletion_log,
            )
            self._mark_step_done(
                job,
                4,
                message=f"auto_backup={auto_backup}, keep={backups_keep}",
            )

            # Step 5: fetch_or_load_fixtures
            self._mark_step_start(job, 5)
            if inject_failure_at_step == 5:
                raise RefreshError("Injected failure at step 5 (fetch_or_load_fixtures)")
            raw_observations: list[dict[str, Any]] = []
            fx_rates: list[dict[str, Any]] = []
            source_vintages: dict[str, str] = {}

            if synthetic_fixtures:
                trade_path = self.fixtures_dir / "synthetic_trade_observations.json"
                fx_path = self.fixtures_dir / "synthetic_fx_rates.csv"
                payload = json.loads(trade_path.read_text(encoding="utf-8"))
                raw_observations = list(payload.get("observations", []))
                fx_rates = _load_synthetic_fx_csv(fx_path)
                for row in raw_observations:
                    sid = str(row.get("source_id") or "synthetic")
                    vid = str(row.get("vintage_id") or "v_synth")
                    source_vintages[sid] = vid
                    submitted_by_source[sid] = submitted_by_source.get(sid, 0) + 1
                if not target_sources:
                    target_sources = sorted(source_vintages.keys())
                for sid in target_sources:
                    job.source_outcomes[sid] = {
                        "status": "succeeded",
                        "is_stale": False,
                        "last_successful_update": _utc_iso(),
                        "error": None,
                    }
            else:
                if source_fetcher is None:
                    raise RefreshError("No source_fetcher configured for live refresh")
                if not target_sources:
                    raise RefreshError("No target sources specified for live refresh")
                if allow_fx_only and not raw_observations and snapshot_builder.get_last_good_id():
                    # FX-only refreshes must not replace an active trade snapshot with an empty trade table.
                    all_fx_only = all(s.startswith("fx_") for s in target_sources)
                    if all_fx_only:
                        raise RefreshError(
                            "FX-only refresh cannot replace an active trade snapshot with an empty trade table."
                        )
                for sid in target_sources:
                    fetched = source_fetcher(sid)
                    vid = fetched.get("vintage_id")
                    if not isinstance(vid, str) or not vid.strip():
                        raise RefreshError(
                            f"Source '{sid}' returned missing/empty vintage_id (refusing to fabricate run date)."
                        )
                    rows = list(fetched.get("observations", []))
                    raw_observations.extend(rows)
                    fx_rates.extend(list(fetched.get("fx_rates", [])))
                    source_vintages[sid] = vid.strip()
                    submitted_by_source[sid] = len(rows)
                    job.source_outcomes[sid] = {
                        "status": "succeeded",
                        "is_stale": False,
                        "last_successful_update": _utc_iso(),
                        "error": None,
                    }

            self._mark_step_done(
                job,
                5,
                message=f"observations={len(raw_observations)}, fx_rates={len(fx_rates)}",
            )

            # Step 6: write_raw_artifacts
            self._mark_step_start(job, 6)
            if inject_failure_at_step == 6:
                raise RefreshError("Injected failure at step 6 (write_raw_artifacts)")
            batch_dir = self.raw_dir / f"batch_{jid}"
            batch_dir.mkdir(parents=True, exist_ok=True)
            raw_obs_path = batch_dir / "observations.json"
            raw_obs_path.write_text(
                json.dumps(
                    {
                        "data_label": "SYNTHETIC" if synthetic_fixtures else "OBSERVED",
                        "is_synthetic": bool(synthetic_fixtures),
                        "observations": raw_observations,
                    },
                    indent=2,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
            self._mark_step_done(job, 6, message=f"Wrote {raw_obs_path.name}")

            # Step 7: normalize_observations
            self._mark_step_start(job, 7)
            if inject_failure_at_step == 7:
                raise RefreshError("Injected failure at step 7 (normalize_observations)")
            normalizer = ObservationNormalizer()
            norm_batch = normalizer.normalize_and_validate(
                raw_observations,
                is_synthetic=bool(synthetic_fixtures),
                data_label="SYNTHETIC" if synthetic_fixtures else "OBSERVED",
            )
            normalized_rows = norm_batch.observations
            for row in normalized_rows:
                sid = str(row.get("source_id") or "")
                accepted_by_source[sid] = accepted_by_source.get(sid, 0) + 1
            for inv in norm_batch.invalid_records:
                sid = ""
                if isinstance(inv, dict):
                    sid = str(inv.get("source_id") or "")
                    if not sid and isinstance(inv.get("record"), dict):
                        sid = str(inv["record"].get("source_id") or "")
                if sid:
                    rejected_by_source[sid] = rejected_by_source.get(sid, 0) + 1
            if norm_batch.invalid_records:
                job.warnings.append(
                    f"{len(norm_batch.invalid_records)} observation(s) failed schema validation during normalization."
                )
            # A01 guard (post-Step 7): never promote if any required trade source has 0 submitted or 0 accepted rows.
            if not allow_fx_only:
                if not raw_observations:
                    raise RefreshError(
                        "A01 guard: refresh aborted — zero trade observations submitted "
                        f"(required_trade_sources={required_trade_sources})."
                    )
                for sid in required_trade_sources:
                    sub_n = submitted_by_source.get(sid, 0)
                    acc_n = accepted_by_source.get(sid, 0)
                    rej_n = rejected_by_source.get(sid, 0)
                    if sub_n == 0 or acc_n == 0:
                        raise RefreshError(
                            f"A01 guard: required trade source '{sid}' has no usable accepted rows "
                            f"(submitted={sub_n}, accepted={acc_n}, rejected={rej_n})."
                        )
            self._mark_step_done(
                job,
                7,
                message=f"accepted={len(normalized_rows)}, rejected={len(norm_batch.invalid_records)}",
            )

            # Step 8: fx_and_derive_indicators
            self._mark_step_start(job, 8)
            if inject_failure_at_step == 8:
                raise RefreshError("Injected failure at step 8 (fx_and_derive_indicators)")
            derived_builder = DerivedIndicatorBuilder()
            derived_rows = derived_builder.build_derived_rows(normalized_rows, fx_rates)
            derived_by_id = {
                str(r["observation_id"]): r for r in derived_rows if r.get("observation_id")
            }
            self._mark_step_done(job, 8, message=f"derived={len(derived_rows)}")

            # Step 9: run_validation_rules
            self._mark_step_start(job, 9)
            if inject_failure_at_step == 9:
                raise RefreshError("Injected failure at step 9 (run_validation_rules)")
            thresholds = ValidationThresholds.from_app_config()
            validator = ValidationEngine(thresholds=thresholds)
            val_result = validator.validate_batch(
                normalized_rows,
                derived_by_obs_id=derived_by_id,
            )
            severity_counts: dict[str, int] = {}
            for issue in val_result.issues:
                severity_counts[issue.severity] = severity_counts.get(issue.severity, 0) + 1
            self._mark_step_done(job, 9, message=f"issues={len(val_result.issues)}")

            # Step 10: update_quarantine_queue
            self._mark_step_start(job, 10)
            if inject_failure_at_step == 10:
                raise RefreshError("Injected failure at step 10 (update_quarantine_queue)")
            quarantine = QuarantineQueue()
            q_added = 0
            for issue in val_result.issues:
                if issue.severity in {"error", "quarantine"}:
                    quarantine.enqueue(issue)
                    q_added += 1
            q_count = len(quarantine.list_entries())
            open_q_ids = quarantine.open_observation_ids()
            # A01 guard (post-Step 10): subtract quarantined IDs and verify usable rows remain per required trade source.
            usable_by_source: dict[str, int] = {}
            for row in normalized_rows:
                oid = str(row.get("observation_id") or "")
                sid = str(row.get("source_id") or "")
                if oid not in open_q_ids:
                    usable_by_source[sid] = usable_by_source.get(sid, 0) + 1
            if not allow_fx_only:
                for sid in required_trade_sources:
                    sub_n = submitted_by_source.get(sid, 0)
                    acc_n = accepted_by_source.get(sid, 0)
                    rej_n = rejected_by_source.get(sid, 0)
                    use_n = usable_by_source.get(sid, 0)
                    if use_n == 0:
                        raise RefreshError(
                            f"A01 guard: required trade source '{sid}' has zero usable rows after quarantine "
                            f"(submitted={sub_n}, accepted={acc_n}, rejected={rej_n}, usable={use_n})."
                        )
            self._mark_step_done(job, 10, message=f"quarantined={q_count}, added={q_added}")

            # Step 11: run_mirror_comparison
            self._mark_step_start(job, 11)
            if inject_failure_at_step == 11:
                raise RefreshError("Injected failure at step 11 (run_mirror_comparison)")
            mirror_engine = MirrorComparisonEngine()
            mirror_rows = mirror_engine.compare(normalized_rows, derived_by_obs_id=derived_by_id)
            self._mark_step_done(job, 11, message=f"mirror_pairs={len(mirror_rows)}")

            # Step 12: build_snapshot_manifest
            self._mark_step_start(job, 12)
            if inject_failure_at_step == 12:
                raise RefreshError("Injected failure at step 12 (build_snapshot_manifest)")
            backend = DuckDBStorageBackend(":memory:")
            backend.write_table("observations_normalized", normalized_rows)
            backend.write_table("trade_observations_derived", derived_rows)
            backend.write_table("fx_rates", fx_rates)
            backend.write_table("validation_issues", [i.to_dict() for i in val_result.issues])
            backend.write_table("quarantine_queue", quarantine.to_records())
            backend.write_table("mirror_comparisons", mirror_rows)

            periods = sorted({str(r.get("period_key")) for r in normalized_rows if r.get("period_key")})
            reporters = sorted({str(r.get("reporter_code_native")) for r in normalized_rows if r.get("reporter_code_native")})
            coverage_summary = {
                "periods": periods,
                "latest_period": periods[-1] if periods else None,
                "reporter_count": len(reporters),
                "observation_count": len(normalized_rows),
                "mirror_pair_count": len(mirror_rows),
            }
            validation_summary = {
                "total_issues": len(val_result.issues),
                "severity_counts": severity_counts,
                "quarantined_count": q_count,
                "rejected_normalization_count": len(norm_batch.invalid_records),
            }
            data_label = "SYNTHETIC" if synthetic_fixtures else "OBSERVED"
            manifest = snapshot_builder.build_snapshot(
                backend=backend,
                source_vintages=source_vintages,
                coverage_summary=coverage_summary,
                stale_sources=[],
                warnings=job.warnings,
                data_label=data_label,
                is_synthetic=bool(synthetic_fixtures),
                validation_summary=validation_summary,
            )
            job.snapshot_id = str(manifest["snapshot_id"])
            self._mark_step_done(job, 12, message=f"snapshot={job.snapshot_id}")

            # Step 13: promote_and_audit
            self._mark_step_start(job, 13)
            if inject_failure_at_step == 13:
                raise RefreshError("Injected failure at step 13 (promote_and_audit)")

            def _pre_promote_backup() -> None:
                if auto_backup:
                    backup_path = backup_manager.create_backup(
                        label="pre_promote",
                        actor=actor,
                    )
                    job.backup_path = str(backup_path)

            snapshot_builder.promote_last_good(
                job.snapshot_id,
                before_promote=_pre_promote_backup,
                actor=actor,
            )
            job.last_good_snapshot_id = snapshot_builder.get_last_good_id()
            job.status = "succeeded"
            job.finished_at = _utc_iso()
            self._mark_step_done(job, 13, message=f"promoted={job.snapshot_id}")

            self.audit_log.append(
                event_type="refresh_succeeded",
                actor=actor,
                entity_id=job.job_id,
                payload={
                    "snapshot_id": job.snapshot_id,
                    "backup_path": job.backup_path,
                    "is_synthetic": job.is_synthetic,
                    "data_label": data_label,
                    "source_outcomes": job.source_outcomes,
                },
            )
            return job
        except Exception as exc:
            failed_idx = job.current_step_index or 1
            self._mark_step_done(job, failed_idx, status="failed", message=str(exc))
            self._record_stale_fallback(
                job,
                error=exc,
                sources=target_sources,
                last_success_by_source=last_success_by_source,
                grace_days=grace_days,
                snapshot_builder=snapshot_builder,
                actor=actor,
            )
            return job
        finally:
            if backend is not None:
                backend.close()

    async def run_refresh_async(self, **kwargs: Any) -> JobStatus:
        """Run the 13-step refresh workflow asynchronously in a worker thread."""
        return await asyncio.to_thread(self.run_refresh, **kwargs)


def build_demo_snapshot(
    *,
    data_dir: str | Path | None = None,
    backups_dir: str | Path | None = None,
    fixtures_dir: str | Path | None = None,
) -> JobStatus:
    """Build and promote an unmistakably labelled SYNTHETIC offline demo snapshot."""
    orchestrator = RefreshOrchestrator(
        data_dir=data_dir,
        backups_dir=backups_dir,
        fixtures_dir=fixtures_dir,
    )
    return orchestrator.run_refresh(synthetic_fixtures=True, actor="cli_demo")
