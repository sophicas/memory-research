"""Immutable snapshot builder, SHA-256 manifest sealer, and atomic last_good pointer."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from memory_intel.audit.log import AuditLog, DeletionLog
from memory_intel.core.constants import load_product_taxonomy
from memory_intel.schema_utils import build_validator
from memory_intel.storage.duckdb_backend import DuckDBStorageBackend

MANIFEST_FILENAME = "snapshot_manifest.json"
LAST_GOOD_POINTER_FILE = "last_good.pointer"
_SNAPSHOT_ID_RE = re.compile(r"^snap_[0-9]{8}_[0-9]{6}(?:_[a-z0-9]+)?$")
_VALID_DATA_LABELS = frozenset({"SYNTHETIC", "OBSERVED", "REAL_PARTIAL", "MIXED"})


class SnapshotError(ValueError):
    """Raised on snapshot integrity, schema, or path-containment violations."""


def sha256_file(path: Path) -> str:
    """Compute lowercase SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_resolve_under(base_dir: Path, relative_path: str | Path) -> Path:
    """Resolve ``relative_path`` strictly beneath ``base_dir``.

    Rejects null bytes, absolute paths, Windows drive prefixes, ``..`` segments,
    and symlinks resolving outside ``base_dir``.
    """
    raw = str(relative_path)
    if "\x00" in raw or not raw.strip():
        raise SnapshotError(f"Unsafe empty or null-byte path rejected: {raw!r}")
    if re.match(r"^[A-Za-z]:", raw):
        raise SnapshotError(f"Absolute drive path rejected: {raw!r}")

    rel = Path(raw.replace("\\", "/"))
    if rel.is_absolute() or ".." in rel.parts:
        raise SnapshotError(f"Path traversal rejected: {raw!r}")

    root = base_dir.resolve()
    candidate = (root / rel).resolve()
    if not candidate.is_relative_to(root):
        raise SnapshotError(f"Resolved path escapes directory {root}: {raw!r}")
    return candidate


def generate_snapshot_id(suffix: str | None = None, *, now: datetime | None = None) -> str:
    """Generate a schema-valid snapshot identifier."""
    ts = (now or datetime.now(UTC)).strftime("%Y%m%d_%H%M%S")
    if suffix:
        cleaned = re.sub(r"[^a-z0-9]+", "", suffix.lower())
        if cleaned:
            return f"snap_{ts}_{cleaned}"
    return f"snap_{ts}"


def _atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text via sibling temp file + ``os.replace``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_", suffix=".part")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _directory_checksum(directory: Path) -> str:
    """Compute a deterministic SHA-256 digest over all relative filenames and hashes."""
    digest = hashlib.sha256()
    for file_path in sorted(p for p in directory.rglob("*") if p.is_file()):
        rel = file_path.relative_to(directory).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b":")
        digest.update(sha256_file(file_path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


class SnapshotBuilder:
    """Builds, verifies, promotes, and prunes immutable snapshots under ``snapshots_dir``."""

    def __init__(
        self,
        snapshots_dir: str | Path,
        *,
        keep: int = 12,
        audit_log: AuditLog | None = None,
        deletion_log: DeletionLog | None = None,
        software_version: str = "0.1.0",
        schema_version: str = "1.0.0",
        methodology_version: str = "0.1.0",
        calculation_version: str = "0.1.0",
        taxonomy_version: str | None = None,
        geo_map_version: str = "1.0.0",
    ) -> None:
        self.snapshots_dir = Path(snapshots_dir)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.keep = max(1, int(keep))
        self.audit_log = audit_log
        self.deletion_log = deletion_log
        self.software_version = software_version
        self.schema_version = schema_version
        self.methodology_version = methodology_version
        self.calculation_version = calculation_version
        self.taxonomy_version = taxonomy_version or load_product_taxonomy()["taxonomy_version"]
        self.geo_map_version = geo_map_version
        self._validator = build_validator("snapshot_manifest.schema.json")

    def _validate_snapshot_id(self, snapshot_id: str) -> str:
        if not _SNAPSHOT_ID_RE.match(snapshot_id):
            raise SnapshotError(f"Invalid snapshot_id format: {snapshot_id!r}")
        return snapshot_id

    def _snapshot_path(self, snapshot_id: str) -> Path:
        self._validate_snapshot_id(snapshot_id)
        return safe_resolve_under(self.snapshots_dir, snapshot_id)

    @property
    def pointer_path(self) -> Path:
        return self.snapshots_dir / LAST_GOOD_POINTER_FILE

    def validate_manifest(self, manifest: dict[str, Any]) -> None:
        """Validate a manifest dict against ``schemas/snapshot_manifest.schema.json``."""
        errors = sorted(self._validator.iter_errors(manifest), key=lambda e: list(e.path))
        if errors:
            messages = "; ".join(
                f"{'/'.join(str(p) for p in err.path) or '<root>'}: {err.message}"
                for err in errors
            )
            raise SnapshotError(f"Manifest failed schema validation: {messages}")

    def build_snapshot(
        self,
        *,
        backend: DuckDBStorageBackend | None = None,
        extra_artifacts: dict[str, Path] | None = None,
        snapshot_id: str | None = None,
        source_vintages: dict[str, str] | None = None,
        coverage_summary: dict[str, Any] | None = None,
        stale_sources: list[str] | None = None,
        warnings: list[str] | None = None,
        data_label: str = "OBSERVED",
        is_synthetic: bool = False,
        validation_summary: dict[str, Any] | None = None,
        is_last_good: bool = False,
    ) -> dict[str, Any]:
        """Build an immutable snapshot directory with SHA-256 manifest."""
        if data_label not in _VALID_DATA_LABELS:
            raise SnapshotError(
                f"Invalid data_label {data_label!r}; expected one of {sorted(_VALID_DATA_LABELS)}"
            )
        if is_synthetic and data_label in {"OBSERVED", "REAL_PARTIAL"}:
            raise SnapshotError(f"Synthetic snapshots must not be labeled {data_label!r}")

        snap_id = snapshot_id or generate_snapshot_id(suffix=uuid.uuid4().hex[:6])
        self._validate_snapshot_id(snap_id)
        final_dir = self._snapshot_path(snap_id)
        if final_dir.exists():
            raise SnapshotError(f"Snapshot already exists (immutable): {snap_id}")

        stage_dir = self.snapshots_dir / f".stage_{snap_id}_{uuid.uuid4().hex[:6]}"
        stage_dir.mkdir(parents=True, exist_ok=True)
        try:
            row_counts: dict[str, int] = {}
            if backend is not None:
                storage_meta = backend.export_snapshot(stage_dir)
                row_counts = dict(storage_meta.get("row_counts", {}))

            if extra_artifacts:
                for rel_name, src_path in sorted(extra_artifacts.items()):
                    dest = safe_resolve_under(stage_dir, rel_name)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_path, dest)

            file_sha256s: dict[str, str] = {}
            for file_path in sorted(p for p in stage_dir.rglob("*") if p.is_file()):
                rel = file_path.relative_to(stage_dir).as_posix()
                if rel == MANIFEST_FILENAME:
                    continue
                file_sha256s[rel] = sha256_file(file_path)

            manifest: dict[str, Any] = {
                "snapshot_id": snap_id,
                "created_ts": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "is_last_good": bool(is_last_good),
                "software_version": self.software_version,
                "schema_version": self.schema_version,
                "methodology_version": self.methodology_version,
                "calculation_version": self.calculation_version,
                "taxonomy_version": self.taxonomy_version,
                "geo_map_version": self.geo_map_version,
                "source_vintages": dict(source_vintages or {}),
                "row_counts": row_counts,
                "coverage_summary": dict(coverage_summary or {}),
                "stale_sources": list(dict.fromkeys(stale_sources or [])),
                "warnings": list(warnings or []),
                "file_sha256s": file_sha256s,
                "data_label": data_label,
                "is_synthetic": bool(is_synthetic),
                "validation_summary": dict(validation_summary or {}),
            }
            self.validate_manifest(manifest)

            manifest_path = stage_dir / MANIFEST_FILENAME
            manifest_path.write_text(
                json.dumps(manifest, indent=2, sort_keys=True),
                encoding="utf-8",
            )
            os.replace(stage_dir, final_dir)
        except Exception:
            if stage_dir.exists():
                shutil.rmtree(stage_dir, ignore_errors=True)
            raise

        if self.audit_log is not None:
            self.audit_log.append(
                event_type="snapshot_built",
                actor="system",
                entity_id=snap_id,
                payload={
                    "data_label": data_label,
                    "is_synthetic": bool(is_synthetic),
                    "artifact_count": len(manifest["file_sha256s"]),
                    "row_counts": row_counts,
                },
            )
        return manifest

    def verify_snapshot(self, snapshot_dir: Path | str) -> dict[str, Any]:
        """Verify manifest schema, strict path containment, and all SHA-256 hashes."""
        snap_root = Path(snapshot_dir).resolve()
        manifest_path = snap_root / MANIFEST_FILENAME
        if not manifest_path.is_file():
            raise SnapshotError(f"Missing {MANIFEST_FILENAME} in {snap_root}")
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise SnapshotError(f"Corrupt manifest JSON in {snap_root}: {exc}") from exc

        self.validate_manifest(manifest)
        for rel_name, expected_hash in sorted(manifest["file_sha256s"].items()):
            artifact = safe_resolve_under(snap_root, rel_name)
            if not artifact.is_file():
                raise SnapshotError(f"Missing snapshot artifact: {rel_name}")
            actual_hash = sha256_file(artifact)
            if actual_hash != expected_hash:
                raise SnapshotError(
                    f"SHA-256 mismatch for {rel_name}: expected {expected_hash}, got {actual_hash}"
                )
        return manifest

    def get_last_good_id(self) -> str | None:
        """Read and validate the active ``last_good`` snapshot ID."""
        if not self.pointer_path.is_file():
            return None
        raw = self.pointer_path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        self._validate_snapshot_id(raw)
        return raw

    def load_manifest(self, snapshot_id: str | None = None, *, verify: bool = True) -> dict[str, Any]:
        """Load manifest for ``snapshot_id`` (defaults to active ``last_good``)."""
        target_id = snapshot_id or self.get_last_good_id()
        if target_id is None:
            raise SnapshotError("No last_good snapshot pointer is set")
        snap_dir = self._snapshot_path(target_id)
        if not snap_dir.is_dir():
            raise SnapshotError(f"Snapshot directory not found: {target_id}")
        if verify:
            return self.verify_snapshot(snap_dir)
        manifest_path = snap_dir / MANIFEST_FILENAME
        return json.loads(manifest_path.read_text(encoding="utf-8"))

    def promote_last_good(
        self,
        snapshot_id: str,
        *,
        before_promote: Callable[[], Any] | None = None,
        actor: str = "system",
    ) -> dict[str, Any]:
        """Verify snapshot, run pre-promotion hook (e.g., backup), and atomically swap pointer."""
        snap_dir = self._snapshot_path(snapshot_id)
        manifest = self.verify_snapshot(snap_dir)
        previous_id = self.get_last_good_id()

        if before_promote is not None:
            before_promote()

        _atomic_write_text(self.pointer_path, snapshot_id + "\n")

        if self.audit_log is not None:
            self.audit_log.append(
                event_type="snapshot_promoted",
                actor=actor,
                entity_id=snapshot_id,
                payload={
                    "previous_last_good": previous_id,
                    "new_last_good": snapshot_id,
                    "data_label": manifest.get("data_label"),
                    "is_synthetic": manifest.get("is_synthetic"),
                },
            )

        self.prune_snapshots(keep=self.keep, actor=actor)
        return manifest

    def list_snapshots(self) -> list[dict[str, Any]]:
        """List all snapshot manifests sorted newest-first."""
        last_good_id = self.get_last_good_id()
        manifests: list[dict[str, Any]] = []
        for entry in self.snapshots_dir.iterdir():
            if not entry.is_dir() or entry.name.startswith("."):
                continue
            if not _SNAPSHOT_ID_RE.match(entry.name):
                continue
            manifest_path = entry / MANIFEST_FILENAME
            if not manifest_path.is_file():
                continue
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["is_active_last_good"] = manifest.get("snapshot_id") == last_good_id
            manifests.append(manifest)
        manifests.sort(key=lambda m: (m.get("created_ts", ""), m.get("snapshot_id", "")), reverse=True)
        return manifests

    def prune_snapshots(self, *, keep: int | None = None, actor: str = "system") -> list[str]:
        """Retain the newest ``keep`` snapshots (never deleting active ``last_good``)."""
        retain = max(1, self.keep if keep is None else int(keep))
        last_good_id = self.get_last_good_id()
        manifests = self.list_snapshots()
        if len(manifests) <= retain:
            return []

        to_keep = {m["snapshot_id"] for m in manifests[:retain]}
        if last_good_id is not None:
            to_keep.add(last_good_id)

        pruned: list[str] = []
        for manifest in manifests:
            snap_id = manifest["snapshot_id"]
            if snap_id in to_keep:
                continue
            snap_dir = self._snapshot_path(snap_id)
            checksum = _directory_checksum(snap_dir)
            shutil.rmtree(snap_dir)
            pruned.append(snap_id)
            if self.deletion_log is not None:
                self.deletion_log.record_deletion(
                    entity_id=snap_id,
                    entity_type="snapshot",
                    reason=f"Retention pruning exceeded keep={retain}",
                    policy=f"snapshots_keep={retain}",
                    checksum=checksum,
                    actor=actor,
                )
        return pruned
