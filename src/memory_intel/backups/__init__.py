"""Local zip backups (outside data/), keep-last-5 rotation, and zip-slip-safe restore."""

from memory_intel.backups.manager import (
    BackupError,
    BackupManager,
    verify_zip_safety,
)

__all__ = [
    "BackupError",
    "BackupManager",
    "verify_zip_safety",
]
