"""Filtered CSV and JSON envelope exporters pinned to frozen snapshot manifests."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from memory_intel.core.flash import flash_schedule_code

if TYPE_CHECKING:
    from memory_intel.api.snapshot_reader import SnapshotBundle

DEFAULT_SOFTWARE_VERSION = "0.1.0"
DEFAULT_SCHEMA_VERSION = "1.0.0"
DEFAULT_METHODOLOGY_VERSION = "1.0.0"
DEFAULT_TAXONOMY_VERSION = "1.0.0"
DEFAULT_GEO_MAP_VERSION = "1.0.0"

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

CSV_COLUMNS: tuple[str, ...] = (
    "observation_id",
    "period_key",
    "frequency",
    "source_id",
    "reporter_code_native",
    "reporter_name_native",
    "reporter_entity_id",
    "partner_code_native",
    "partner_name_native",
    "partner_entity_id",
    "flow_code",
    "product_code_native",
    "product_desc_native",
    "harmonised_product_id",
    "classification_system",
    "classification_revision",
    "customs_regime",
    "valuation_basis",
    "incoterm_basis",
    "re_export_indicator",
    "native_value",
    "native_currency",
    "source_usd_value",
    "canonical_usd_value",
    "usd_value_source",
    "fx_rate_used",
    "fx_source",
    "fx_period",
    "quantity_1",
    "quantity_1_unit",
    "implied_unit_value_usd",
    "unit_value_valid",
    "unit_value_suppress_reason",
    "quality_status",
    "revision_status",
    "licence_status",
    "vintage_id",
    "publication_date",
    "retrieval_ts_utc",
    "source_url",
    "is_synthetic",
    "data_label",
    "notes_caveats",
)


def compute_manifest_sha256(manifest: dict[str, Any] | None) -> str:
    """Return lowercase SHA-256 hex digest of canonicalized manifest JSON."""
    canonical = json.dumps(
        manifest or {},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def sanitize_csv_cell(value: Any) -> Any:
    """Neutralize CSV formula injection on string cells without altering numeric values.

    Spreadsheet applications (Excel, LibreOffice Calc) may execute cells starting
    with ``=``, ``+``, ``-``, ``@``, ``\\t``, or ``\\r``. Numeric ``int`` / ``float``
    values (including negative numbers) are preserved unchanged.
    """
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, (list, dict)):
        text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    else:
        text = str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


def matches_product_group(row: dict[str, Any], product_group: str) -> bool:
    pg = product_group.strip().lower()
    code = str(row.get("product_code_native") or "")
    hid = str(row.get("harmonised_product_id") or "").lower()
    desc = str(row.get("product_desc_native") or "").lower()
    if pg in {"memory", "memory_ic", "ic_memory", "hs_854232"}:
        return code.startswith("854232") or "memory" in hid
    if pg in {"ssd", "solid_state", "hs_852351"}:
        return code.startswith("852351") or "ssd" in hid or "solid" in desc
    if pg in {"dram"}:
        return "dram" in hid or "dram" in desc
    # Older snapshots used memory_ic_nand for generic Flash. Neither that
    # legacy ID nor a product description establishes a specific architecture.
    if pg in {"nand", "nor", "memory_ic_nand", "memory_ic_nor"}:
        return False
    if pg in {"flash", "memory_ic_flash"}:
        return flash_schedule_code(code, row.get("source_id"), row.get("flow_code"), row.get("period_key")) is not None
    return pg in hid or pg in desc or pg in code.lower()


def filter_trade_rows(
    rows: list[dict[str, Any]],
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    reporter: str | None = None,
    partner: str | None = None,
    flow: str | None = None,
    hs_code: str | None = None,
    product_group: str | None = None,
    source_id: str | None = None,
    valuation_basis: str | None = None,
    status: str | None = None,
    search: str | None = None,
    include_reexports: bool = False,
) -> list[dict[str, Any]]:
    """Filter observations matching ``/api/trade`` semantics (Q15 default excludes re-exports)."""
    result: list[dict[str, Any]] = []
    search_q = search.strip().lower() if search and search.strip() else None
    rep_q = reporter.strip().lower() if reporter and reporter.strip() else None
    par_q = partner.strip().lower() if partner and partner.strip() else None
    flow_q = flow.strip().lower() if flow and flow.strip() else None
    hs_q = hs_code.strip().lower() if hs_code and hs_code.strip() else None
    src_q = source_id.strip().lower() if source_id and source_id.strip() else None
    val_q = valuation_basis.strip().lower() if valuation_basis and valuation_basis.strip() else None
    st_q = status.strip().lower() if status and status.strip() else None

    for row in rows:
        period = str(row.get("period_key") or "")
        if date_from and period and period < date_from.strip():
            continue
        if date_to and period and period > date_to.strip():
            continue
        if not include_reexports and str(row.get("flow_code") or "").lower() in {
            "re_export",
            "re_import",
        }:
            continue
        if rep_q:
            candidates = {
                str(row.get("reporter_code_native") or "").lower(),
                str(row.get("reporter_name_native") or "").lower(),
                str(row.get("reporter_entity_id") or "").lower(),
            }
            if not any(rep_q in c for c in candidates):
                continue
        if par_q:
            candidates = {
                str(row.get("partner_code_native") or "").lower(),
                str(row.get("partner_name_native") or "").lower(),
                str(row.get("partner_entity_id") or "").lower(),
            }
            if not any(par_q in c for c in candidates):
                continue
        if flow_q and str(row.get("flow_code") or "").lower() != flow_q:
            continue
        if hs_q and not str(row.get("product_code_native") or "").lower().startswith(hs_q):
            continue
        if product_group and product_group.strip() and not matches_product_group(row, product_group):
            continue
        if src_q and str(row.get("source_id") or "").lower() != src_q:
            continue
        if val_q:
            vb = str(row.get("valuation_basis") or "").lower()
            inc = str(row.get("incoterm_basis") or "").lower()
            if vb != val_q and inc != val_q:
                continue
        if st_q and str(row.get("quality_status") or "").lower() != st_q:
            continue
        if search_q:
            haystack = " ".join(
                str(row.get(k) or "")
                for k in (
                    "observation_id",
                    "source_id",
                    "reporter_name_native",
                    "reporter_code_native",
                    "partner_name_native",
                    "partner_code_native",
                    "product_code_native",
                    "product_desc_native",
                    "period_key",
                    "quality_status",
                    "notes_caveats",
                )
            ).lower()
            if search_q not in haystack:
                continue
        result.append(row)
    return result


def _deterministic_sort(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        rows,
        key=lambda r: (
            str(r.get("period_key") or ""),
            str(r.get("source_id") or ""),
            str(r.get("reporter_code_native") or ""),
            str(r.get("partner_code_native") or ""),
            str(r.get("flow_code") or ""),
            str(r.get("product_code_native") or ""),
            str(r.get("observation_id") or ""),
        ),
    )


def _resolve_generated_ts(generated_ts: str | None) -> str:
    if generated_ts and generated_ts.strip():
        return generated_ts.strip()
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _extract_version_meta(bundle: SnapshotBundle) -> dict[str, str]:
    m = bundle.manifest or {}
    return {
        "software_version": str(m.get("software_version") or DEFAULT_SOFTWARE_VERSION),
        "schema_version": str(m.get("schema_version") or DEFAULT_SCHEMA_VERSION),
        "methodology_version": str(m.get("methodology_version") or DEFAULT_METHODOLOGY_VERSION),
        "taxonomy_version": str(m.get("taxonomy_version") or DEFAULT_TAXONOMY_VERSION),
        "geo_map_version": str(m.get("geo_map_version") or DEFAULT_GEO_MAP_VERSION),
    }


def _build_caveats(bundle: SnapshotBundle, include_reexports: bool) -> list[str]:
    caveats: list[str] = []
    if bundle.is_synthetic:
        caveats.append(
            "SYNTHETIC DATA — DEMO FIXTURE: Offline test observations only; NOT real trade evidence."
        )
    elif bundle.data_label.upper() == "REAL_PARTIAL":
        scope_note = (bundle.manifest.get("coverage_summary") or {}).get(
            "scope_note",
            "Partial keyless Wave 1 coverage only; NOT complete global trade totals.",
        )
        caveats.append(f"REAL_PARTIAL — {scope_note}")
        failed = (bundle.manifest.get("coverage_summary") or {}).get("sources_failed") or []
        if failed:
            caveats.append(
                f"Failed/missing Wave 1 source(s) (no synthetic substitution): {', '.join(map(str, failed))}."
            )
    if not include_reexports:
        caveats.append(
            "Re-exports and re-imports excluded by default (Q15); pass include_reexports=true to include."
        )
    else:
        caveats.append("Re-exports and re-imports INCLUDED in this export alongside direct flows.")
    caveats.extend(
        [
            "HS 854232 combines DRAM, NAND/Flash, and other memory ICs at 6-digit level; SSD (HS 852351) is kept separate.",
            "True zeros (observed_true_zero) are never collapsed with missing, unreported, confidential, blocked, or source_error states.",
            "Implied unit values are suppressed whenever quantity <= 0, missing, or units differ; they are NOT contract ASPs.",
            "Missing FX rates are marked incompatible_currency without carry-forward.",
            "FOB (exports) and CIF (imports) are kept strictly separate with no silent mirror reconciliation.",
        ]
    )
    stale = bundle.manifest.get("stale_sources") or []
    if stale:
        caveats.append(f"Stale sources retained from prior valid snapshot: {', '.join(map(str, stale))}.")
    for warn in bundle.manifest.get("warnings") or []:
        caveats.append(str(warn))
    return caveats


def _normalize_filters(filters: dict[str, Any] | None) -> dict[str, Any]:
    raw = filters or {}
    return {
        "date_from": raw.get("date_from"),
        "date_to": raw.get("date_to"),
        "reporter": raw.get("reporter"),
        "partner": raw.get("partner"),
        "flow": raw.get("flow"),
        "hs_code": raw.get("hs_code"),
        "product_group": raw.get("product_group"),
        "source_id": raw.get("source_id"),
        "valuation_basis": raw.get("valuation_basis"),
        "status": raw.get("status"),
        "search": raw.get("search"),
        "include_reexports": bool(raw.get("include_reexports", False)),
    }


def export_csv(
    bundle: SnapshotBundle,
    rows: list[dict[str, Any]],
    *,
    bom: bool = False,
    include_caveats_header: bool = False,
    filters: dict[str, Any] | None = None,
    generated_ts: str | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Export filtered trade observations to deterministic UTF-8 (or UTF-8-BOM) CSV.

    Returns ``(csv_bytes, companion_metadata)``.
    """
    norm_filters = _normalize_filters(filters)
    filtered = filter_trade_rows(rows, **norm_filters)
    ordered = _deterministic_sort(filtered)

    ts = _resolve_generated_ts(generated_ts)
    manifest_sha256 = compute_manifest_sha256(bundle.manifest)
    versions = _extract_version_meta(bundle)
    caveats = _build_caveats(bundle, norm_filters["include_reexports"])

    metadata: dict[str, Any] = {
        "snapshot_id": bundle.snapshot_id,
        "manifest_sha256": manifest_sha256,
        **versions,
        "is_synthetic": bundle.is_synthetic,
        "data_label": bundle.data_label,
        "filters_applied": norm_filters,
        "row_count": len(ordered),
        "bom": bool(bom),
        "include_caveats_header": bool(include_caveats_header),
        "caveats": caveats,
        "generated_ts": ts,
    }

    buf = io.StringIO()
    if include_caveats_header:
        buf.write(f"# snapshot_id={bundle.snapshot_id or 'none'}\n")
        buf.write(f"# manifest_sha256={manifest_sha256}\n")
        buf.write(f"# data_label={bundle.data_label}\n")
        buf.write(f"# is_synthetic={str(bundle.is_synthetic).lower()}\n")
        buf.write(f"# software_version={versions['software_version']}\n")
        buf.write(f"# schema_version={versions['schema_version']}\n")
        buf.write(f"# methodology_version={versions['methodology_version']}\n")
        buf.write(f"# taxonomy_version={versions['taxonomy_version']}\n")
        buf.write(f"# geo_map_version={versions['geo_map_version']}\n")
        buf.write(f"# generated_ts={ts}\n")
        buf.write(f"# row_count={len(ordered)}\n")
        buf.write(
            "# filters_applied="
            + json.dumps(norm_filters, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            + "\n"
        )
        for idx, note in enumerate(caveats, start=1):
            buf.write(f"# caveat_{idx}={note}\n")

    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for row in ordered:
        writer.writerow([sanitize_csv_cell(row.get(col)) for col in CSV_COLUMNS])

    encoded = buf.getvalue().encode("utf-8")
    if bom:
        encoded = b"\xef\xbb\xbf" + encoded
    return encoded, metadata


def export_json(
    bundle: SnapshotBundle,
    rows: list[dict[str, Any]],
    *,
    filters: dict[str, Any] | None = None,
    generated_ts: str | None = None,
) -> dict[str, Any]:
    """Export filtered trade observations wrapped in a provenance-pinned JSON envelope."""
    norm_filters = _normalize_filters(filters)
    filtered = filter_trade_rows(rows, **norm_filters)
    ordered = _deterministic_sort(filtered)

    ts = _resolve_generated_ts(generated_ts)
    manifest_sha256 = compute_manifest_sha256(bundle.manifest)
    versions = _extract_version_meta(bundle)
    caveats = _build_caveats(bundle, norm_filters["include_reexports"])

    return {
        "snapshot_id": bundle.snapshot_id,
        "manifest_sha256": manifest_sha256,
        **versions,
        "is_synthetic": bundle.is_synthetic,
        "data_label": bundle.data_label,
        "filters_applied": norm_filters,
        "row_count": len(ordered),
        "caveats": caveats,
        "generated_ts": ts,
        "records": ordered,
    }


def export_json_bytes(
    bundle: SnapshotBundle,
    rows: list[dict[str, Any]],
    *,
    filters: dict[str, Any] | None = None,
    generated_ts: str | None = None,
    indent: int = 2,
) -> bytes:
    """Serialize ``export_json`` output deterministically as UTF-8 bytes."""
    envelope = export_json(bundle, rows, filters=filters, generated_ts=generated_ts)
    return json.dumps(envelope, indent=indent, sort_keys=True, ensure_ascii=False).encode("utf-8")
