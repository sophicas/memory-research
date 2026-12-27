"""DuckDB + Parquet implementation of StorageBackend with parameterized queries."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from memory_intel.storage.base import (
    ALLOWED_TABLES,
    CANONICAL_TABLES,
    StorageBackend,
    StorageError,
)

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PARTITION_SAFE_RE = re.compile(r"[^A-Za-z0-9_.-]+")

# Explicit Arrow schemas for canonical tables to preserve exact NULL/type semantics.
_STRING_LIST = pa.list_(pa.string())

_TABLE_SCHEMAS: dict[str, pa.Schema] = {
    "observations_normalized": pa.schema(
        [
            ("observation_id", pa.string()),
            ("source_id", pa.string()),
            ("dataset_id", pa.string()),
            ("quantity_2_unit", pa.string()),
            ("is_complete_period", pa.bool_()),
            ("raw_artifact_id", pa.string()),
            ("record_hash", pa.string()),
            ("reporter_name_native", pa.string()),
            ("reporter_code_native", pa.string()),
            ("partner_name_native", pa.string()),
            ("partner_code_native", pa.string()),
            ("flow_code", pa.string()),
            ("period_key", pa.string()),
            ("frequency", pa.string()),
            ("product_code_native", pa.string()),
            ("product_desc_native", pa.string()),
            ("classification_system", pa.string()),
            ("classification_revision", pa.string()),
            ("customs_regime", pa.string()),
            ("native_value", pa.float64()),
            ("native_currency", pa.string()),
            ("source_usd_value", pa.float64()),
            ("derived_usd_value", pa.float64()),
            ("fx_rate_used", pa.float64()),
            ("fx_source", pa.string()),
            ("fx_period", pa.string()),
            ("quantity_1", pa.float64()),
            ("quantity_1_unit", pa.string()),
            ("quantity_2", pa.float64()),
            ("valuation_basis", pa.string()),
            ("incoterm_basis", pa.string()),
            ("re_export_indicator", pa.string()),
            ("source_publisher", pa.string()),
            ("dataset_name", pa.string()),
            ("source_url", pa.string()),
            ("retrieval_ts_utc", pa.string()),
            ("publication_date", pa.string()),
            ("vintage_id", pa.string()),
            ("revision_status", pa.string()),
            ("licence_status", pa.string()),
            ("quality_status", pa.string()),
            ("validation_flags", _STRING_LIST),
            ("notes_caveats", pa.string()),
        ]
    ),
    "trade_observations_derived": pa.schema(
        [
            ("observation_id", pa.string()),
            ("source_id", pa.string()),
            ("period_key", pa.string()),
            ("frequency", pa.string()),
            ("flow_code", pa.string()),
            ("classification_revision", pa.string()),
            ("product_code_native", pa.string()),
            ("canonical_usd_value", pa.float64()),
            ("usd_value_source", pa.string()),
            ("derived_usd_value", pa.float64()),
            ("fx_rate_used", pa.float64()),
            ("fx_source", pa.string()),
            ("fx_period", pa.string()),
            ("implied_unit_value_usd", pa.float64()),
            ("unit_value_valid", pa.bool_()),
            ("unit_value_suppress_reason", pa.string()),
            ("quantity_1_unit", pa.string()),
            ("harmonised_product_id", pa.string()),
            ("concordance_version", pa.string()),
            ("mapping_confidence", pa.string()),
            ("reporter_entity_id", pa.string()),
            ("partner_entity_id", pa.string()),
            ("geo_map_version", pa.string()),
            ("formula_version", pa.string()),
            ("quality_status", pa.string()),
            ("calculation_confidence", pa.string()),
            ("notes_caveats", pa.string()),
        ]
    ),
    "fx_rates": pa.schema(
        [
            ("currency", pa.string()),
            ("period_key", pa.string()),
            ("frequency", pa.string()),
            ("usd_per_native", pa.float64()),
            ("fx_source", pa.string()),
            ("publication_date", pa.string()),
            ("vintage_id", pa.string()),
            ("is_synthetic", pa.bool_()),
            ("notes", pa.string()),
        ]
    ),
    "validation_issues": pa.schema(
        [
            ("issue_id", pa.string()),
            ("rule_id", pa.string()),
            ("severity", pa.string()),
            ("message", pa.string()),
            ("source_id", pa.string()),
            ("observation_id", pa.string()),
            ("target_key", pa.string()),
            ("expected_value", pa.string()),
            ("actual_value", pa.string()),
            ("detected_at", pa.string()),
        ]
    ),
    "quarantine_queue": pa.schema(
        [
            ("issue_id", pa.string()),
            ("rule_id", pa.string()),
            ("severity", pa.string()),
            ("message", pa.string()),
            ("source_id", pa.string()),
            ("observation_id", pa.string()),
            ("target_key", pa.string()),
            ("expected_value", pa.string()),
            ("actual_value", pa.string()),
            ("detected_at", pa.string()),
            ("resolution_status", pa.string()),
            ("reviewer", pa.string()),
            ("reviewed_at", pa.string()),
            ("justification", pa.string()),
        ]
    ),
    "mirror_comparisons": pa.schema(
        [
            ("period_key", pa.string()),
            ("frequency", pa.string()),
            ("product_equivalence_key", pa.string()),
            ("classification_revision", pa.string()),
            ("direction_reversed", pa.bool_()),
            ("flow_compatible", pa.bool_()),
            ("quantity_basis_compatible", pa.bool_()),
            ("unit_compatible", pa.bool_()),
            ("reporter_entity_id", pa.string()),
            ("partner_entity_id", pa.string()),
            ("reporter_obs_id", pa.string()),
            ("partner_obs_id", pa.string()),
            ("reporter_value_usd", pa.float64()),
            ("partner_value_usd", pa.float64()),
            ("reporter_basis", pa.string()),
            ("partner_basis", pa.string()),
            ("abs_diff_usd", pa.float64()),
            ("sym_pct_diff", pa.float64()),
            ("historical_deviation", pa.float64()),
            ("exceeds_trigger", pa.bool_()),
            ("compatibility_status", pa.string()),
            ("freight_insurance_note", pa.string()),
            ("caveats", pa.string()),
        ]
    ),
    "qualitative_items": pa.schema(
        [
            ("item_id", pa.string()),
            ("source_id", pa.string()),
            ("source_tier", pa.string()),
            ("data_label", pa.string()),
            ("title", pa.string()),
            ("summary", pa.string()),
            ("url", pa.string()),
            ("published_at", pa.string()),
            ("retrieved_at", pa.string()),
            ("author", pa.string()),
            ("tags", _STRING_LIST),
            ("is_synthetic", pa.bool_()),
        ]
    ),
}


def _validate_table_name(table_name: str) -> str:
    if table_name not in ALLOWED_TABLES:
        raise StorageError(
            f"Unknown or disallowed table name '{table_name}'. "
            f"Allowed: {sorted(ALLOWED_TABLES)}"
        )
    return table_name


def _validate_identifier(name: str, allowed_columns: set[str] | None = None) -> str:
    if not _IDENT_RE.match(name):
        raise StorageError(f"Invalid SQL identifier: {name!r}")
    if allowed_columns is not None and name not in allowed_columns:
        raise StorageError(f"Unknown column identifier: {name!r}")
    return name


def _sanitize_partition_value(val: Any) -> str:
    if val is None or str(val).strip() == "":
        return "__NULL__"
    return _PARTITION_SAFE_RE.sub("_", str(val).strip())


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _rows_to_arrow_table(table_name: str, rows: Sequence[Mapping[str, Any]]) -> pa.Table:
    schema = _TABLE_SCHEMAS[table_name]
    columns: dict[str, list[Any]] = {field.name: [] for field in schema}
    for row in rows:
        for field in schema:
            columns[field.name].append(row.get(field.name))
    return pa.table(columns, schema=schema)


class DuckDBStorageBackend(StorageBackend):
    """DuckDB + Parquet analytical storage backend.

    Args:
        db_path: Path to a DuckDB database file, or ``":memory:"`` for ephemeral tests.
        base_dir: Optional directory for Parquet partition storage. Must be explicitly
            configured when calling ``write_parquet_partition`` / ``read_parquet_partition``.
    """

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        *,
        base_dir: str | Path | None = None,
    ) -> None:
        self.db_path = str(db_path)
        self.base_dir = Path(base_dir) if base_dir is not None else None
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = duckdb.connect(self.db_path)

    def _register_and_write(
        self,
        table_name: str,
        rows: Sequence[Mapping[str, Any]],
        *,
        overwrite: bool,
    ) -> int:
        tbl = _validate_table_name(table_name)
        arrow_table = _rows_to_arrow_table(tbl, rows)
        tmp_view = f"__tmp_{tbl}"
        # DuckDB 2.x keeps a relation handle on the connection after some DDL
        # calls. Consume a trivial result before registering the next Arrow
        # relation so repeated writes remain compatible with 1.x and 2.x.
        self._conn.execute("SELECT 1").fetchall()
        self._conn.register(tmp_view, arrow_table)
        try:
            if overwrite or not self.table_exists(tbl):
                self._conn.execute(
                    f'CREATE OR REPLACE TABLE "{tbl}" AS SELECT * FROM "{tmp_view}"'
                ).fetchall()
            else:
                self._conn.execute(f'INSERT INTO "{tbl}" SELECT * FROM "{tmp_view}"').fetchall()
        finally:
            self._conn.unregister(tmp_view)
        return len(rows)

    def write_table(
        self,
        table_name: str,
        rows: Sequence[Mapping[str, Any]],
        *,
        overwrite: bool = True,
    ) -> int:
        return self._register_and_write(table_name, rows, overwrite=overwrite)

    def append_table(
        self,
        table_name: str,
        rows: Sequence[Mapping[str, Any]],
    ) -> int:
        if not rows and self.table_exists(_validate_table_name(table_name)):
            return 0
        return self._register_and_write(table_name, rows, overwrite=False)

    def read_table(
        self,
        table_name: str,
        *,
        filters: Mapping[str, Any] | None = None,
        order_by: Sequence[str] | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        tbl = _validate_table_name(table_name)
        if not self.table_exists(tbl):
            return []

        allowed_cols = {field.name for field in _TABLE_SCHEMAS[tbl]}
        sql_parts = [f'SELECT * FROM "{tbl}"']
        params: list[Any] = []

        if filters:
            clauses: list[str] = []
            for key, value in filters.items():
                col = _validate_identifier(key, allowed_cols)
                if value is None:
                    clauses.append(f'"{col}" IS NULL')
                else:
                    clauses.append(f'"{col}" = ?')
                    params.append(value)
            if clauses:
                sql_parts.append("WHERE " + " AND ".join(clauses))

        if order_by:
            order_cols: list[str] = []
            for spec in order_by:
                parts = spec.strip().split()
                if not parts or len(parts) > 2:
                    raise StorageError(f"Invalid order_by specification: {spec!r}")
                col = _validate_identifier(parts[0], allowed_cols)
                direction = parts[1].upper() if len(parts) == 2 else "ASC"
                if direction not in ("ASC", "DESC"):
                    raise StorageError(f"Invalid sort direction: {direction!r}")
                order_cols.append(f'"{col}" {direction}')
            sql_parts.append("ORDER BY " + ", ".join(order_cols))

        if limit is not None:
            if not isinstance(limit, int) or limit < 0:
                raise StorageError(f"Invalid limit: {limit!r}")
            sql_parts.append("LIMIT ?")
            params.append(limit)

        query = " ".join(sql_parts)
        cursor = self._conn.execute(query, params)
        col_names = [desc[0] for desc in cursor.description]
        return [dict(zip(col_names, row, strict=True)) for row in cursor.fetchall()]

    def table_exists(self, table_name: str) -> bool:
        tbl = _validate_table_name(table_name)
        row = self._conn.execute(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_name = ?",
            [tbl],
        ).fetchone()
        return bool(row and row[0] > 0)

    def count_rows(self, table_name: str) -> int:
        tbl = _validate_table_name(table_name)
        if not self.table_exists(tbl):
            return 0
        row = self._conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()
        return int(row[0]) if row else 0

    def list_tables(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
        present = {r[0] for r in rows}
        return sorted(t for t in CANONICAL_TABLES if t in present)

    def _require_base_dir(self) -> Path:
        if self.base_dir is None:
            raise StorageError(
                "base_dir must be configured on DuckDBStorageBackend for Parquet partition operations."
            )
        return self.base_dir

    def write_parquet_partition(
        self,
        table_name: str,
        rows: Sequence[Mapping[str, Any]],
        *,
        partition_key: str | None = None,
    ) -> list[Path]:
        tbl = _validate_table_name(table_name)
        base = self._require_base_dir()
        table_dir = base / tbl
        table_dir.mkdir(parents=True, exist_ok=True)
        written: list[Path] = []

        if partition_key is None:
            out_path = table_dir / "data.parquet"
            arrow_tbl = _rows_to_arrow_table(tbl, rows)
            pq.write_table(arrow_tbl, out_path, compression="snappy")
            written.append(out_path)
            return written

        allowed_cols = {field.name for field in _TABLE_SCHEMAS[tbl]}
        pkey = _validate_identifier(partition_key, allowed_cols)
        groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
        for row in rows:
            groups[_sanitize_partition_value(row.get(pkey))].append(row)

        for pval, group_rows in sorted(groups.items()):
            part_dir = table_dir / f"{pkey}={pval}"
            part_dir.mkdir(parents=True, exist_ok=True)
            out_path = part_dir / "data.parquet"
            arrow_tbl = _rows_to_arrow_table(tbl, group_rows)
            pq.write_table(arrow_tbl, out_path, compression="snappy")
            written.append(out_path)
        return written

    def read_parquet_partition(
        self,
        table_name: str,
        *,
        partition_key: str | None = None,
        partition_value: str | None = None,
    ) -> list[dict[str, Any]]:
        tbl = _validate_table_name(table_name)
        base = self._require_base_dir()
        table_dir = base / tbl
        if not table_dir.exists():
            return []

        if partition_key is not None and partition_value is not None:
            allowed_cols = {field.name for field in _TABLE_SCHEMAS[tbl]}
            pkey = _validate_identifier(partition_key, allowed_cols)
            pval = _sanitize_partition_value(partition_value)
            target = table_dir / f"{pkey}={pval}" / "data.parquet"
            if not target.is_file():
                return []
            return pq.ParquetFile(target).read().to_pylist()

        parquet_files = sorted(table_dir.rglob("*.parquet"))
        if not parquet_files:
            return []
        tables = [pq.ParquetFile(pf).read() for pf in parquet_files]
        return pa.concat_tables(tables).to_pylist()

    def export_snapshot(self, snapshot_dir: Path) -> dict[str, Any]:
        snapshot_dir = Path(snapshot_dir)
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        row_counts: dict[str, int] = {}
        file_sha256s: dict[str, str] = {}

        for tbl in self.list_tables():
            arrow_tbl = self._conn.execute(f'SELECT * FROM "{tbl}"').to_arrow_table()
            out_name = f"{tbl}.parquet"
            out_path = snapshot_dir / out_name
            pq.write_table(arrow_tbl, out_path, compression="snappy")
            row_counts[tbl] = int(arrow_tbl.num_rows)
            file_sha256s[out_name] = _sha256_file(out_path)

        metadata = {
            "created_ts_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "backend": "duckdb_parquet",
            "row_counts": row_counts,
            "file_sha256s": file_sha256s,
        }
        meta_path = snapshot_dir / "storage_metadata.json"
        meta_path.write_text(json.dumps(metadata, indent=2, sort_keys=True), encoding="utf-8")
        return metadata

    def load_snapshot(self, snapshot_dir: Path, *, verify_hashes: bool = True) -> dict[str, Any]:
        snapshot_dir = Path(snapshot_dir)
        meta_path = snapshot_dir / "storage_metadata.json"
        if not meta_path.is_file():
            raise StorageError(f"Missing snapshot metadata file: {meta_path}")
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        file_hashes: dict[str, str] = metadata.get("file_sha256s", {})

        snapshot_root = snapshot_dir.resolve()
        for rel_name, expected_hash in sorted(file_hashes.items()):
            rel_path = Path(rel_name)
            if rel_path.is_absolute() or ".." in rel_path.parts:
                raise StorageError(f"Unsafe snapshot file path rejected: {rel_name!r}")
            parquet_path = (snapshot_root / rel_path).resolve()
            if not parquet_path.is_relative_to(snapshot_root):
                raise StorageError(f"Snapshot file path escapes snapshot directory: {rel_name!r}")
            if not parquet_path.is_file():
                raise StorageError(f"Missing snapshot table file: {parquet_path}")
            if verify_hashes:
                actual_hash = _sha256_file(parquet_path)
                if actual_hash != expected_hash:
                    raise StorageError(
                        f"Checksum mismatch for {rel_name}: "
                        f"expected {expected_hash}, got {actual_hash}"
                    )
            tbl = parquet_path.stem
            _validate_table_name(tbl)
            arrow_tbl = pq.read_table(parquet_path)
            tmp_view = f"__snap_{tbl}"
            self._conn.register(tmp_view, arrow_tbl)
            try:
                self._conn.execute(
                    f'CREATE OR REPLACE TABLE "{tbl}" AS SELECT * FROM "{tmp_view}"'
                )
            finally:
                self._conn.unregister(tmp_view)

        return metadata

    def close(self) -> None:
        self._conn.close()
