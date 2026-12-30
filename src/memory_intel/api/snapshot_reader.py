"""Read-only snapshot reader backed by Parquet files in the promoted last_good snapshot."""

from __future__ import annotations

import copy
import json
import math
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from memory_intel.snapshots.builder import (
    LAST_GOOD_POINTER_FILE,
    MANIFEST_FILENAME,
    SnapshotBuilder,
    safe_resolve_under,
)


def _clean_value(val: Any) -> Any:
    """Convert NaN/Inf floats and numpy/arrow scalars to JSON-safe Python types."""
    if val is None or isinstance(val, (str, int, bool)):
        return val
    if isinstance(val, float):
        if math.isnan(val) or math.isinf(val):
            return None
        return val
    if isinstance(val, list):
        return [_clean_value(v) for v in val]
    if isinstance(val, dict):
        return {k: _clean_value(v) for k, v in val.items()}
    return val


def _read_parquet_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    table = pq.read_table(path)
    raw_rows = table.to_pylist()
    for row in raw_rows:
        for k, v in row.items():
            if v is None or isinstance(v, (str, int, bool)):
                continue
            cleaned = _clean_value(v)
            if cleaned is not v:
                row[k] = cleaned
    return raw_rows


def _build_banner_meta(
    snapshot_id: str | None,
    manifest: dict[str, Any],
    data_label: str,
    is_synthetic: bool,
    created_ts: str | None,
) -> dict[str, Any]:
    return {
        "snapshot_id": snapshot_id,
        "data_label": data_label,
        "is_synthetic": is_synthetic,
        "created_ts": created_ts,
        "banner_text": (
            "SYNTHETIC DATA — DEMO FIXTURE. Offline test observations only; NOT real trade evidence."
            if is_synthetic
            else (
                "NO SNAPSHOT LOADED. Build a synthetic demo snapshot or run refresh in /operator."
                if snapshot_id is None
                else (
                    "LIVE PARTIAL DATA — WAVE 1 (EU + SG). "
                    f"FX: {', '.join(sorted(k for k in manifest.get('source_vintages', {}) if k.startswith('fx_'))) or 'see manifest'}. "
                    f"Vintages: {', '.join(f'{k} {v}' for k, v in manifest.get('source_vintages', {}).items())}. "
                    "Partial keyless coverage only; NOT complete global trade totals."
                    if data_label.upper() == "REAL_PARTIAL"
                    else f"Snapshot {snapshot_id} ({data_label})"
                )
            )
        ),
        "stale_sources": list(manifest.get("stale_sources") or []),
        "warnings": list(manifest.get("warnings") or []),
        "source_vintages": dict(manifest.get("source_vintages") or {}),
        "coverage_summary": dict(manifest.get("coverage_summary") or {}),
        "validation_summary": dict(manifest.get("validation_summary") or {}),
    }


@dataclass
class SnapshotBundle:
    """In-memory read-only view of the active promoted snapshot."""

    snapshot_id: str | None
    manifest: dict[str, Any]
    data_label: str
    is_synthetic: bool
    created_ts: str | None
    observations: list[dict[str, Any]]
    derived: list[dict[str, Any]]
    mirror_comparisons: list[dict[str, Any]]
    validation_issues: list[dict[str, Any]]
    quarantine_queue: list[dict[str, Any]]
    fx_rates: list[dict[str, Any]]
    qualitative_items: list[dict[str, Any]]

    def banner_meta(self) -> dict[str, Any]:
        return _build_banner_meta(
            self.snapshot_id,
            self.manifest,
            self.data_label,
            self.is_synthetic,
            self.created_ts,
        )


class SnapshotReader:
    """Reads the currently promoted ``last_good`` snapshot with lightweight caching."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.snapshots_dir = self.data_dir / "snapshots"
        self._lock = threading.Lock()
        self._cache_generation: int = 0
        self._cached_id: str | None = None
        self._cached_bundle: SnapshotBundle | None = None
        self._cached_merged_id: str | None = None
        self._cached_merged: list[dict[str, Any]] | None = None
        self._cached_meta_id: str | None = None
        self._cached_meta: dict[str, Any] | None = None

    def get_last_good_id(self) -> str | None:
        pointer = self.snapshots_dir / LAST_GOOD_POINTER_FILE
        if not pointer.is_file():
            return None
        val = pointer.read_text(encoding="utf-8").strip()
        return val or None

    def load_banner_meta(self, snapshot_id: str | None = None) -> dict[str, Any]:
        """Read only ``last_good.pointer`` and ``manifest.json`` without loading parquet tables."""
        explicit_id = snapshot_id.strip() if snapshot_id and snapshot_id.strip() else None
        snap_id = explicit_id if explicit_id is not None else self.get_last_good_id()
        if snap_id is None:
            return _build_banner_meta(None, {}, "NO_SNAPSHOT", False, None)

        with self._lock:
            if self._cached_bundle is not None and self._cached_id == snap_id:
                return self._cached_bundle.banner_meta()
            if self._cached_meta is not None and self._cached_meta_id == snap_id:
                return copy.deepcopy(self._cached_meta)
            gen = self._cache_generation

        snap_dir = safe_resolve_under(self.snapshots_dir, snap_id)
        if explicit_id is not None and not snap_dir.is_dir():
            raise FileNotFoundError(f"Snapshot not found: {snap_id}")
        manifest_path = snap_dir / MANIFEST_FILENAME
        manifest: dict[str, Any] = {}
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        is_synthetic = bool(manifest.get("is_synthetic", False))
        data_label = str(manifest.get("data_label", "SYNTHETIC" if is_synthetic else "OBSERVED"))
        meta = _build_banner_meta(snap_id, manifest, data_label, is_synthetic, manifest.get("created_ts"))
        if explicit_id is None or snap_id == self.get_last_good_id():
            with self._lock:
                if gen == self._cache_generation:
                    self._cached_meta_id = snap_id
                    self._cached_meta = meta
        return copy.deepcopy(meta)

    def list_snapshots(self) -> list[dict[str, Any]]:
        if not self.snapshots_dir.is_dir():
            return []
        builder = SnapshotBuilder(self.snapshots_dir)
        return builder.list_snapshots()

    def load_snapshot(self, snapshot_id: str | None = None) -> SnapshotBundle:
        """Load a specific frozen snapshot by ID, or the active ``last_good`` snapshot when omitted."""
        explicit_id = snapshot_id.strip() if snapshot_id and snapshot_id.strip() else None
        snap_id = explicit_id if explicit_id is not None else self.get_last_good_id()
        if snap_id is None:
            return SnapshotBundle(
                snapshot_id=None,
                manifest={},
                data_label="NO_SNAPSHOT",
                is_synthetic=False,
                created_ts=None,
                observations=[],
                derived=[],
                mirror_comparisons=[],
                validation_issues=[],
                quarantine_queue=[],
                fx_rates=[],
                qualitative_items=[],
            )

        with self._lock:
            if self._cached_bundle is not None and self._cached_id == snap_id:
                return self._cached_bundle
            gen = self._cache_generation

        snap_dir = safe_resolve_under(self.snapshots_dir, snap_id)
        if explicit_id is not None and not snap_dir.is_dir():
            raise FileNotFoundError(f"Snapshot not found: {snap_id}")
        manifest_path = snap_dir / MANIFEST_FILENAME
        manifest: dict[str, Any] = {}
        if manifest_path.is_file():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        is_synthetic = bool(manifest.get("is_synthetic", False))
        data_label = str(manifest.get("data_label", "SYNTHETIC" if is_synthetic else "OBSERVED"))

        bundle = SnapshotBundle(
            snapshot_id=snap_id,
            manifest=manifest,
            data_label=data_label,
            is_synthetic=is_synthetic,
            created_ts=manifest.get("created_ts"),
            observations=_read_parquet_rows(snap_dir / "observations_normalized.parquet"),
            derived=_read_parquet_rows(snap_dir / "trade_observations_derived.parquet"),
            mirror_comparisons=_read_parquet_rows(snap_dir / "mirror_comparisons.parquet"),
            validation_issues=_read_parquet_rows(snap_dir / "validation_issues.parquet"),
            quarantine_queue=_read_parquet_rows(snap_dir / "quarantine_queue.parquet"),
            fx_rates=_read_parquet_rows(snap_dir / "fx_rates.parquet"),
            qualitative_items=_read_parquet_rows(snap_dir / "qualitative_items.parquet"),
        )
        if explicit_id is None or snap_id == self.get_last_good_id():
            with self._lock:
                if gen == self._cache_generation:
                    self._cached_id = snap_id
                    self._cached_bundle = bundle
                    self._cached_merged_id = None
                    self._cached_merged = None
        return bundle

    def load_active(self) -> SnapshotBundle:
        return self.load_snapshot(None)

    def merged_observations(self, bundle: SnapshotBundle | None = None) -> list[dict[str, Any]]:
        """Join normalized observations with their derived fields by ``observation_id``."""
        active = bundle or self.load_active()
        with self._lock:
            if (
                active.snapshot_id is not None
                and self._cached_merged is not None
                and self._cached_merged_id == active.snapshot_id
                and active is self._cached_bundle
            ):
                return self._cached_merged
            gen = self._cache_generation

        derived_by_id = {row["observation_id"]: row for row in active.derived if row.get("observation_id")}
        merged: list[dict[str, Any]] = []
        for obs in active.observations:
            oid = obs.get("observation_id")
            drv = derived_by_id.get(oid, {})
            canonical_usd = drv.get("canonical_usd_value")
            if canonical_usd is None:
                canonical_usd = obs.get("source_usd_value")
            if canonical_usd is None:
                canonical_usd = drv.get("derived_usd_value") or obs.get("derived_usd_value")

            merged.append(
                {
                    **obs,
                    "canonical_usd_value": canonical_usd,
                    "usd_value_source": drv.get("usd_value_source"),
                    "implied_unit_value_usd": drv.get("implied_unit_value_usd"),
                    "unit_value_valid": drv.get("unit_value_valid"),
                    "unit_value_suppress_reason": drv.get("unit_value_suppress_reason"),
                    "harmonised_product_id": drv.get("harmonised_product_id"),
                    "concordance_version": drv.get("concordance_version"),
                    "mapping_confidence": drv.get("mapping_confidence"),
                    "reporter_entity_id": drv.get("reporter_entity_id"),
                    "partner_entity_id": drv.get("partner_entity_id"),
                    "geo_map_version": drv.get("geo_map_version"),
                    "formula_version": drv.get("formula_version"),
                    "calculation_confidence": drv.get("calculation_confidence"),
                    "is_synthetic": active.is_synthetic,
                    "data_label": active.data_label,
                }
            )
        with self._lock:
            if (
                gen == self._cache_generation
                and active.snapshot_id is not None
                and active is self._cached_bundle
            ):
                self._cached_merged_id = active.snapshot_id
                self._cached_merged = merged
        return merged

    def invalidate(self) -> None:
        with self._lock:
            self._cache_generation += 1
            self._cached_id = None
            self._cached_bundle = None
            self._cached_merged_id = None
            self._cached_merged = None
            self._cached_meta_id = None
            self._cached_meta = None
