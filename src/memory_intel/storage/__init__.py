"""Analytical storage layer (replaceable backend + DuckDB/Parquet implementation)."""

from memory_intel.storage.base import (
    ALLOWED_TABLES,
    CANONICAL_TABLES,
    StorageBackend,
    StorageError,
)
from memory_intel.storage.duckdb_backend import DuckDBStorageBackend

__all__ = [
    "ALLOWED_TABLES",
    "CANONICAL_TABLES",
    "DuckDBStorageBackend",
    "StorageBackend",
    "StorageError",
]
