"""Automatic and manual local zip backups with keep-last-5 rotation and zip-slip-safe restore."""

from __future__ import annotations

import hashlib
import re
import stat
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from memory_intel.audit.log import AuditLog, DeletionLog
from memory_intel.snapshots.builder import MANIFEST_FILENAME, SnapshotBuilder, sha256_file

_EXCLUDED_NAMES = frozenset({".env", ".env.local", "secrets.json", "credentials.json"})
_EXCLUDED_SUFFIXES = (".tmp", ".part", ".lock")
_SAFE_LABEL_RE = re.compile(r"[^a-z0-9_-]+")


class BackupError(ValueError):
    """Raised on backup boundary violations, unsafe zip members, or restore failures."""


def _is_excluded(rel_path: Path) -> bool:
    name = rel_path.name.lower()
    if name in _EXCLUDED_NAMES or name.startswith(".env."):
        return True
    if name.startswith(".tmp_") or name.endswith(_EXCLUDED_SUFFIXES):
        return True
    return False


def _zip_entry_is_symlink(info: zipfile.ZipInfo) -> bool:
    # Unix file mode sits in the upper 16 bits of external_attr.
    mode = (info.external_attr >> 16) & 0xFFFF
    return stat.S_ISLNK(mode)


def verify_zip_safety(zf: zipfile.ZipFile, target_dir: Path) -> list[str]:
    """Validate every zip member against zip-slip, absolute paths, and symlink attacks.

    Returns the list of verified member names. Raises ``BackupError`` on any unsafe entry.
    """
    target_root = target_dir.resolve()
    safe_members: list[str] = []

    for info in zf.infolist():
        name = info.filename
        if "\x00" in name:
            raise BackupError(f"Unsafe null byte in zip entry: {name!r}")
        if _zip_entry_is_symlink(info):
            raise BackupError(f"Symlink entry rejected in zip archive: {name!r}")

        normalized = name.replace("\\", "/")
        if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
            raise BackupError(f"Absolute path entry rejected in zip archive: {name!r}")

        parts = Path(normalized).parts
        if ".." in parts:
            raise BackupError(f"Path traversal entry rejected in zip archive: {name!r}")

        dest = (target_root / normalized).resolve()
        if not dest.is_relative_to(target_root):
            raise BackupError(f"Zip entry escapes target directory {target_root}: {name!r}")

        safe_members.append(name)

    return safe_members


class BackupManager:
    """Manages local zip backups stored strictly outside ``data_dir``."""

    def __init__(
        self,
        data_dir: str | Path,
        backups_dir: str | Path,
        *,
        keep: int = 5,
        audit_log: AuditLog | None = None,
        deletion_log: DeletionLog | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.backups_dir = Path(backups_dir)
        self.keep = max(1, int(keep))
        self.audit_log = audit_log
        self.deletion_log = deletion_log

        data_resolved = self.data_dir.resolve()
        backups_resolved = self.backups_dir.resolve()
        if backups_resolved == data_resolved or backups_resolved.is_relative_to(data_resolved):
            raise BackupError(
                f"backups_dir ({self.backups_dir}) must be outside data_dir ({self.data_dir})"
            )

    def _sanitize_label(self, label: str) -> str:
        cleaned = _SAFE_LABEL_RE.sub("_", label.strip().lower()).strip("_")
        return cleaned or "manual"

    def list_backups(self) -> list[Path]:
        """List backup zip archives sorted newest-first."""
        if not self.backups_dir.is_dir():
            return []
        archives = [
            p
            for p in self.backups_dir.iterdir()
            if p.is_file() and p.suffix == ".zip" and p.name.startswith("backup_")
        ]
        archives.sort(key=lambda p: p.name, reverse=True)
        return archives

    def create_backup(self, *, label: str = "manual", actor: str = "system") -> Path:
        """Create a zip archive of ``data_dir`` under ``backups_dir`` and rotate old backups."""
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        safe_label = self._sanitize_label(label)
        ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
        archive_path = self.backups_dir / f"backup_{ts}_{safe_label}.zip"

        file_count = 0
        with zipfile.ZipFile(archive_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            if self.data_dir.is_dir():
                for file_path in sorted(p for p in self.data_dir.rglob("*") if p.is_file()):
                    rel = file_path.relative_to(self.data_dir)
                    if _is_excluded(rel):
                        continue
                    zf.write(file_path, arcname=rel.as_posix())
                    file_count += 1

        archive_sha = sha256_file(archive_path)
        if self.audit_log is not None:
            self.audit_log.append(
                event_type="backup_created",
                actor=actor,
                entity_id=archive_path.name,
                payload={
                    "archive": archive_path.name,
                    "label": safe_label,
                    "file_count": file_count,
                    "size_bytes": archive_path.stat().st_size,
                    "sha256": archive_sha,
                },
            )

        self.rotate_backups(keep=self.keep, actor=actor)
        return archive_path

    def rotate_backups(self, *, keep: int | None = None, actor: str = "system") -> list[Path]:
        """Keep only the newest ``keep`` backup archives, logging pruned deletions."""
        retain = max(1, self.keep if keep is None else int(keep))
        archives = self.list_backups()
        if len(archives) <= retain:
            return []

        removed: list[Path] = []
        for old_archive in archives[retain:]:
            checksum = sha256_file(old_archive)
            old_archive.unlink()
            removed.append(old_archive)
            if self.deletion_log is not None:
                self.deletion_log.record_deletion(
                    entity_id=old_archive.name,
                    entity_type="backup_archive",
                    reason=f"Backup rotation exceeded keep={retain}",
                    policy=f"backups_keep={retain}",
                    checksum=checksum,
                    actor=actor,
                )
        return removed

    def restore_backup(
        self,
        archive_path: str | Path,
        target_dir: str | Path,
        *,
        verify_manifests: bool = True,
        actor: str = "system",
    ) -> dict[str, Any]:
        """Safely extract a zip backup into ``target_dir`` and verify snapshot SHA-256 hashes."""
        archive = Path(archive_path)
        if not archive.is_file():
            raise BackupError(f"Backup archive not found: {archive}")

        target = Path(target_dir)
        target.mkdir(parents=True, exist_ok=True)
        target_root = target.resolve()

        with zipfile.ZipFile(archive, mode="r") as zf:
            members = verify_zip_safety(zf, target_root)
            extracted_files: list[str] = []
            for name in members:
                info = zf.getinfo(name)
                if info.is_dir():
                    continue
                dest = (target_root / name.replace("\\", "/")).resolve()
                if not dest.is_relative_to(target_root):
                    raise BackupError(f"Zip entry escapes target directory: {name!r}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, dest.open("wb") as dst:
                    while True:
                        chunk = src.read(65536)
                        if not chunk:
                            break
                        dst.write(chunk)
                extracted_files.append(name)

        verified_snapshots: list[str] = []
        if verify_manifests:
            manifest_files = sorted(target_root.rglob(MANIFEST_FILENAME))
            for manifest_path in manifest_files:
                snap_dir = manifest_path.parent
                builder = SnapshotBuilder(snap_dir.parent)
                manifest = builder.verify_snapshot(snap_dir)
                verified_snapshots.append(str(manifest["snapshot_id"]))

        archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
        result: dict[str, Any] = {
            "status": "restored_verified" if verify_manifests else "restored_unverified",
            "archive": str(archive),
            "archive_sha256": archive_sha,
            "target_dir": str(target_root),
            "extracted_file_count": len(extracted_files),
            "verified_snapshots": verified_snapshots,
        }
        if self.audit_log is not None:
            self.audit_log.append(
                event_type="backup_restored",
                actor=actor,
                entity_id=archive.name,
                payload={
                    "target_dir": str(target_root),
                    "extracted_file_count": len(extracted_files),
                    "verified_snapshots": verified_snapshots,
                    "archive_sha256": archive_sha,
                },
            )
        return result
