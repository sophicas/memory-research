"""Replaceable StorageBackend ABC for analytical tables, Parquet partitions, and snapshots."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

# Canonical tables required by Phase 3 storage contract.
CANONICAL_TABLES: tuple[str, ...] = (
    "observations_normalized",
    "trade_observations_derived",
    "fx_rates",
    "validation_issues",
    "quarantine_queue",
    "mirror_comparisons",
    "qualitative_items",
)

ALLOWED_TABLES: frozenset[str] = frozenset(CANONICAL_TABLES)


class StorageError(RuntimeError):
    """Raised when a storage operation fails or violates contract."""


class StorageBackend(ABC):
    """Abstract analytical storage backend.

    Implementations must preserve NULL semantics (never coerce NULL to 0),
    reject unknown table names, and use parameterized queries for all values.
    """

    @abstractmethod
    def write_table(
        self,
        table_name: str,
        rows: Sequence[Mapping[str, Any]],
        *,
        overwrite: bool = True,
    ) -> int:
        """Write rows into ``table_name`` (replacing existing data when ``overwrite=True``).

        Returns the number of rows written.
        """

    @abstractmethod
    def append_table(
        self,
        table_name: str,
        rows: Sequence[Mapping[str, Any]],
    ) -> int:
        """Append rows to ``table_name``. Returns the number of rows appended."""

    @abstractmethod
    def read_table(
        self,
        table_name: str,
        *,
        filters: Mapping[str, Any] | None = None,
        order_by: Sequence[str] | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        """Read rows from ``table_name`` with optional equality filters."""

    @abstractmethod
    def table_exists(self, table_name: str) -> bool:
        """Return True if ``table_name`` exists in the backend."""

    @abstractmethod
    def count_rows(self, table_name: str) -> int:
        """Return the row count for ``table_name`` (0 if table does not exist)."""

    @abstractmethod
    def list_tables(self) -> list[str]:
        """Return sorted list of existing canonical tables in the backend."""

    @abstractmethod
    def write_parquet_partition(
        self,
        table_name: str,
        rows: Sequence[Mapping[str, Any]],
        *,
        partition_key: str | None = None,
    ) -> list[Path]:
        """Persist ``rows`` as Parquet file(s) under the configured ``base_dir``."""

    @abstractmethod
    def read_parquet_partition(
        self,
        table_name: str,
        *,
        partition_key: str | None = None,
        partition_value: str | None = None,
    ) -> list[dict[str, Any]]:
        """Read Parquet file(s) for ``table_name`` from the configured ``base_dir``."""

    @abstractmethod
    def export_snapshot(self, snapshot_dir: Path) -> dict[str, Any]:
        """Write all populated canonical tables as Parquet + SHA-256 manifest metadata."""

    @abstractmethod
    def load_snapshot(self, snapshot_dir: Path, *, verify_hashes: bool = True) -> dict[str, Any]:
        """Load canonical tables from ``snapshot_dir`` and optionally verify SHA-256 hashes."""

    @abstractmethod
    def close(self) -> None:
        """Close underlying database connections and release resources."""

    def __enter__(self) -> StorageBackend:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()
