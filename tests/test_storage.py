"""Tests for StorageBackend ABC and DuckDBStorageBackend (DuckDB + Parquet)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from memory_intel.storage import (
    CANONICAL_TABLES,
    DuckDBStorageBackend,
    StorageBackend,
    StorageError,
)


def _sample_obs(obs_id: str, period_key: str, source_usd: float | None) -> dict:
    return {
        "observation_id": obs_id,
        "source_id": "synth_trade_a",
        "dataset_id": "synth_ds_01",
        "quantity_2_unit": None,
        "is_complete_period": True,
        "raw_artifact_id": "raw_001",
        "record_hash": "a" * 64,
        "reporter_name_native": "Republic of Korea",
        "reporter_code_native": "410",
        "partner_name_native": "China",
        "partner_code_native": "156",
        "flow_code": "export",
        "period_key": period_key,
        "frequency": "M",
        "product_code_native": "854232",
        "product_desc_native": "Memories",
        "classification_system": "HS",
        "classification_revision": "HS2022",
        "customs_regime": "general",
        "native_value": source_usd,
        "native_currency": "USD",
        "source_usd_value": source_usd,
        "derived_usd_value": None,
        "fx_rate_used": None,
        "fx_source": None,
        "fx_period": None,
        "quantity_1": 100.0 if source_usd else None,
        "quantity_1_unit": "kg" if source_usd else None,
        "quantity_2": None,
        "valuation_basis": "fob",
        "incoterm_basis": "FOB",
        "re_export_indicator": "direct_only",
        "source_publisher": "SYNTHETIC Publisher",
        "dataset_name": "SYNTHETIC Dataset",
        "source_url": "https://example.invalid/synth",
        "retrieval_ts_utc": "2025-12-20T00:00:00Z",
        "publication_date": "2025-12-15",
        "vintage_id": "v20251220_000000_synth",
        "revision_status": "initial",
        "licence_status": "permitted",
        "quality_status": "observed_positive" if source_usd else "missing",
        "validation_flags": ["VR-18"] if obs_id == "obs_1" else [],
        "notes_caveats": "[SYNTHETIC] test row",
    }


def test_duckdb_backend_implements_abc_and_all_canonical_tables() -> None:
    with DuckDBStorageBackend(":memory:") as db:
        assert isinstance(db, StorageBackend)
        for tbl in CANONICAL_TABLES:
            assert not db.table_exists(tbl)
            assert db.count_rows(tbl) == 0
            db.write_table(tbl, [])
            assert db.table_exists(tbl)
            assert db.count_rows(tbl) == 0
        assert db.list_tables() == sorted(CANONICAL_TABLES)


def test_write_append_read_preserves_null_vs_zero_and_list_columns() -> None:
    with DuckDBStorageBackend(":memory:") as db:
        rows = [
            _sample_obs("obs_1", "2025-11", 1_000_000.0),
            _sample_obs("obs_2", "2025-11", None),
            {**_sample_obs("obs_3", "2025-11", 0.0), "quality_status": "observed_true_zero"},
        ]
        written = db.write_table("observations_normalized", rows)
        assert written == 3
        assert db.count_rows("observations_normalized") == 3

        # Append one more row
        appended = db.append_table(
            "observations_normalized", [_sample_obs("obs_4", "2025-10", 500_000.0)]
        )
        assert appended == 1
        assert db.count_rows("observations_normalized") == 4

        null_rows = db.read_table("observations_normalized", filters={"source_usd_value": None})
        assert len(null_rows) == 1
        assert null_rows[0]["observation_id"] == "obs_2"
        assert null_rows[0]["source_usd_value"] is None
        assert null_rows[0]["quality_status"] == "missing"

        zero_rows = db.read_table("observations_normalized", filters={"source_usd_value": 0.0})
        assert len(zero_rows) == 1
        assert zero_rows[0]["observation_id"] == "obs_3"
        assert zero_rows[0]["quality_status"] == "observed_true_zero"

        flagged = db.read_table("observations_normalized", filters={"observation_id": "obs_1"})
        assert flagged[0]["validation_flags"] == ["VR-18"]


def test_parameterized_queries_reject_disallowed_tables_and_injection() -> None:
    with DuckDBStorageBackend(":memory:") as db:
        db.write_table("observations_normalized", [_sample_obs("obs_1", "2025-11", 100.0)])

        with pytest.raises(StorageError, match="disallowed table"):
            db.read_table("observations_normalized; DROP TABLE observations_normalized;--")

        with pytest.raises(StorageError, match="Invalid SQL identifier"):
            db.read_table("observations_normalized", filters={"1=1 OR observation_id": "x"})

        # SQL injection payload passed as parameter value is safely treated as a literal string.
        res = db.read_table(
            "observations_normalized", filters={"observation_id": "obs_1' OR '1'='1"}
        )
        assert res == []
        assert db.count_rows("observations_normalized") == 1


def test_parquet_partitions_roundtrip(tmp_path: Path) -> None:
    parquet_dir = tmp_path / "parquet"
    rows = [
        _sample_obs("obs_1", "2025-10", 1_000_000.0),
        _sample_obs("obs_2", "2025-11", 2_000_000.0),
    ]
    with DuckDBStorageBackend(":memory:", base_dir=parquet_dir) as db:
        written = db.write_parquet_partition(
            "observations_normalized", rows, partition_key="period_key"
        )
        assert len(written) == 2
        assert all(p.is_file() for p in written)
        assert (parquet_dir / "observations_normalized" / "period_key=2025-10" / "data.parquet").is_file()
        assert (parquet_dir / "observations_normalized" / "period_key=2025-11" / "data.parquet").is_file()

        oct_rows = db.read_parquet_partition(
            "observations_normalized", partition_key="period_key", partition_value="2025-10"
        )
        assert len(oct_rows) == 1
        assert oct_rows[0]["observation_id"] == "obs_1"

        all_rows = db.read_parquet_partition("observations_normalized")
        assert len(all_rows) == 2


def test_snapshot_export_load_and_hash_verification(tmp_path: Path) -> None:
    snap_dir = tmp_path / "snap_01"
    with DuckDBStorageBackend(":memory:") as src:
        src.write_table("observations_normalized", [_sample_obs("obs_1", "2025-11", 100.0)])
        src.write_table(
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
                    "notes": "[SYNTHETIC]",
                }
            ],
        )
        meta = src.export_snapshot(snap_dir)
        assert meta["row_counts"]["observations_normalized"] == 1
        assert meta["row_counts"]["fx_rates"] == 1
        assert (snap_dir / "storage_metadata.json").is_file()

    with DuckDBStorageBackend(":memory:") as dst:
        loaded = dst.load_snapshot(snap_dir, verify_hashes=True)
        assert loaded["row_counts"]["observations_normalized"] == 1
        assert dst.count_rows("observations_normalized") == 1
        assert dst.count_rows("fx_rates") == 1

    # Tamper with metadata hash to verify checksum check rejects corruption.
    meta_path = snap_dir / "storage_metadata.json"
    bad_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    bad_meta["file_sha256s"]["fx_rates.parquet"] = "0" * 64
    meta_path.write_text(json.dumps(bad_meta), encoding="utf-8")

    with DuckDBStorageBackend(":memory:") as dst2, pytest.raises(StorageError, match="Checksum mismatch"):
        dst2.load_snapshot(snap_dir, verify_hashes=True)
