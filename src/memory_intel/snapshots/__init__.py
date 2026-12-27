"""Immutable snapshot builder, manifest SHA-256 verification, and atomic last_good promotion."""

from memory_intel.snapshots.builder import (
    LAST_GOOD_POINTER_FILE,
    MANIFEST_FILENAME,
    SnapshotBuilder,
    SnapshotError,
    generate_snapshot_id,
    safe_resolve_under,
    sha256_file,
)

__all__ = [
    "LAST_GOOD_POINTER_FILE",
    "MANIFEST_FILENAME",
    "SnapshotBuilder",
    "SnapshotError",
    "generate_snapshot_id",
    "safe_resolve_under",
    "sha256_file",
]
