"""Self-contained 14-section Executive HTML Briefing generator with inline Apache ECharts."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from memory_intel.reporting.exporters import (
    DEFAULT_GEO_MAP_VERSION,
    DEFAULT_METHODOLOGY_VERSION,
    DEFAULT_SCHEMA_VERSION,
    DEFAULT_SOFTWARE_VERSION,
    DEFAULT_TAXONOMY_VERSION,
    compute_manifest_sha256,
)

if TYPE_CHECKING:
    from memory_intel.api.catalog_reader import CatalogReader
    from memory_intel.api.snapshot_reader import SnapshotBundle

_REPORTING_DIR = Path(__file__).resolve().parent
_TEMPLATES_DIR = _REPORTING_DIR / "templates"
_ECHARTS_ASSET_PATH = _REPORTING_DIR / "assets" / "echarts.min.js"

_AGGREGATE_CODES = frozenset({"WLD", "AREAS_NES", "CONFIDENTIAL", "UNKNOWN", "0", "899"})
_NON_NUMERIC_STATUSES = frozenset(
    {"missing", "unreported", "confidential", "blocked", "source_error"}
)


def _safe_json_for_script(obj: Any) -> str:
    """Serialize JSON deterministically and escape ``</`` to avoid script-tag breakout."""
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return raw.replace("</", "<\\/")


def _fmt_usd(value: float | None) -> str:
    if value is None:
        return "—"
    if value < 0:
        return f"-${abs(value):,.0f}"
    return f"${value:,.0f}"


def _fmt_usd_m(value: float | None) -> str:
    if value is None:
        return "—"
    m = value / 1_000_000.0
    if m < 0:
        return f"-${abs(m):,.1f}M"
    return f"${m:,.1f}M"


def _fmt_pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:+.1f}%"


def _numeric_usd(row: dict[str, Any]) -> float | None:
    status = str(row.get("quality_status") or "")
    if status not in {"observed_positive", "observed_true_zero"}:
        return None
    val = row.get("canonical_usd_value")
    if val is None:
        return 0.0 if status == "observed_true_zero" else None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _is_non_mappable(row: dict[str, Any]) -> bool:
    code = str(row.get("partner_code_native") or "").strip().upper()
    eid = str(row.get("partner_entity_id") or "").strip().upper()
    name = str(row.get("partner_name_native") or "").strip().lower()
    return code in _AGGREGATE_CODES or eid in _AGGREGATE_CODES or name in {
        "world",
        "areas, nes",
        "confidential",
        "unknown",
    }


def _compute_hhi(values_by_entity: dict[str, float]) -> dict[str, Any]:
    positives = {k: v for k, v in values_by_entity.items() if v is not None and v > 0}
    total = sum(positives.values())
    if total <= 0 or not positives:
        return {
            "hhi": None,
            "top3_share_pct": None,
            "classification": "not_computable",
            "entity_count": 0,
        }
    shares = sorted((v / total for v in positives.values()), reverse=True)
    hhi = sum((s * 100.0) ** 2 for s in shares)
    top3_share = sum(shares[:3]) * 100.0
    if hhi < 1500:
        classification = "Unconcentrated"
    elif hhi <= 2500:
        classification = "Moderately concentrated"
    else:
        classification = "Highly concentrated"
    return {
        "hhi": round(hhi),
        "top3_share_pct": round(top3_share, 1),
        "classification": classification,
        "entity_count": len(positives),
    }


def _load_echarts_js() -> str:
    if not _ECHARTS_ASSET_PATH.is_file():
        raise FileNotFoundError(
            f"Bundled ECharts asset missing at {_ECHARTS_ASSET_PATH}. "
            "Copy frontend/node_modules/echarts/dist/echarts.min.js before generating briefings."
        )
    return _ECHARTS_ASSET_PATH.read_text(encoding="utf-8")


def _merge_rows(bundle: SnapshotBundle) -> list[dict[str, Any]]:
    derived_by_id = {r["observation_id"]: r for r in bundle.derived if r.get("observation_id")}
    merged: list[dict[str, Any]] = []
    for obs in bundle.observations:
        oid = obs.get("observation_id")
        drv = derived_by_id.get(oid, {})
        canonical = drv.get("canonical_usd_value")
        if canonical is None:
            canonical = obs.get("source_usd_value")
        if canonical is None:
            canonical = drv.get("derived_usd_value") or obs.get("derived_usd_value")
        merged.append(
            {
                **obs,
                "canonical_usd_value": canonical,
                "usd_value_source": drv.get("usd_value_source"),
                "implied_unit_value_usd": drv.get("implied_unit_value_usd"),
                "unit_value_valid": drv.get("unit_value_valid"),
                "unit_value_suppress_reason": drv.get("unit_value_suppress_reason"),
                "harmonised_product_id": drv.get("harmonised_product_id"),
                "reporter_entity_id": drv.get("reporter_entity_id"),
                "partner_entity_id": drv.get("partner_entity_id"),
                "geo_map_version": drv.get("geo_map_version"),
            }
        )
    return merged


def _build_context(
    bundle: SnapshotBundle,
    rows: list[dict[str, Any]],
    catalog: CatalogReader,
    *,
    generated_ts: str,
) -> dict[str, Any]:
    manifest = bundle.manifest or {}
    manifest_sha256 = compute_manifest_sha256(manifest)
    versions = {
        "software_version": str(manifest.get("software_version") or DEFAULT_SOFTWARE_VERSION),
        "schema_version": str(manifest.get("schema_version") or DEFAULT_SCHEMA_VERSION),
        "methodology_version": str(manifest.get("methodology_version") or DEFAULT_METHODOLOGY_VERSION),
        "calculation_version": str(manifest.get("calculation_version") or DEFAULT_METHODOLOGY_VERSION),
        "dashboard_version": str(manifest.get("dashboard_version") or DEFAULT_SOFTWARE_VERSION),
        "taxonomy_version": str(manifest.get("taxonomy_version") or DEFAULT_TAXONOMY_VERSION),
        "geo_map_version": str(manifest.get("geo_map_version") or DEFAULT_GEO_MAP_VERSION),
    }

    from memory_intel.derived.metrics import compute_trade_summary, resolve_disjoint_rows

    # Separate direct flows vs re-exports / unspecified regime using shared M02 rules
    direct_rows, _disjoint_exclusions = resolve_disjoint_rows(rows, regime_mode="direct")
    reexport_rows = [
        r for r in rows if str(r.get("flow_code") or "").lower() in {"re_export", "re_import"}
    ]
    unspecified_regime_rows = [
        r
        for r in rows
        if str(r.get("re_export_indicator") or "").lower() in {"includes_re_export", "unspecified"}
        or str(r.get("customs_regime") or "").lower() == "unspecified"
    ]

    # Aggregations on direct flows (Q15)
    total_export_usd = 0.0
    total_import_usd = 0.0
    monthly_map: dict[str, dict[str, float]] = defaultdict(lambda: {"export": 0.0, "import": 0.0})
    reporter_totals: dict[str, dict[str, Any]] = {}
    partner_totals: dict[str, dict[str, Any]] = {}
    corridor_totals: dict[tuple[str, str, str], dict[str, Any]] = {}
    non_mappable_rows: dict[str, float] = defaultdict(float)
    product_totals: dict[str, dict[str, Any]] = {}
    status_counts: dict[str, int] = defaultdict(int)
    source_counts: dict[str, int] = defaultdict(int)
    unit_valid_count = 0
    unit_suppressed_count = 0
    unit_suppress_reasons: dict[str, int] = defaultdict(int)
    incompatible_currency_count = 0

    for row in rows:
        st = str(row.get("quality_status") or "missing")
        status_counts[st] += 1
        src = str(row.get("source_id") or "unknown")
        source_counts[src] += 1
        if st == "incompatible_currency":
            incompatible_currency_count += 1
        if row.get("unit_value_valid") is True:
            unit_valid_count += 1
        elif row.get("unit_value_suppress_reason"):
            unit_suppressed_count += 1
            unit_suppress_reasons[str(row["unit_value_suppress_reason"])] += 1

    hhi_input: dict[str, float] = defaultdict(float)

    for row in direct_rows:
        flow = str(row.get("flow_code") or "").lower()
        period = str(row.get("period_key") or "unknown")
        usd = _numeric_usd(row)

        pcode = str(row.get("product_code_native") or "unspecified")
        pdesc = str(row.get("product_desc_native") or pcode)
        pentry = product_totals.setdefault(
            pcode,
            {"code": pcode, "description": pdesc, "count": 0, "export_usd": 0.0, "import_usd": 0.0},
        )
        pentry["count"] += 1

        if usd is None:
            continue

        if flow == "export":
            total_export_usd += usd
            monthly_map[period]["export"] += usd
            pentry["export_usd"] += usd
        elif flow == "import":
            total_import_usd += usd
            monthly_map[period]["import"] += usd
            pentry["import_usd"] += usd

        rep_code = str(row.get("reporter_entity_id") or row.get("reporter_code_native") or "UNK")
        rep_name = str(row.get("reporter_name_native") or rep_code)
        rep = reporter_totals.setdefault(
            rep_code, {"code": rep_code, "name": rep_name, "export_usd": 0.0, "import_usd": 0.0, "total_usd": 0.0}
        )
        if flow == "export":
            rep["export_usd"] += usd
            hhi_input[rep_code] += usd
        elif flow == "import":
            rep["import_usd"] += usd
        rep["total_usd"] += usd

        par_code = str(row.get("partner_entity_id") or row.get("partner_code_native") or "UNK")
        par_name = str(row.get("partner_name_native") or par_code)
        if _is_non_mappable(row):
            non_mappable_rows[f"{par_name} ({par_code})"] += usd
        else:
            par = partner_totals.setdefault(
                par_code, {"code": par_code, "name": par_name, "export_usd": 0.0, "import_usd": 0.0, "total_usd": 0.0}
            )
            if flow == "export":
                par["export_usd"] += usd
            elif flow == "import":
                par["import_usd"] += usd
            par["total_usd"] += usd

            ckey = (rep_code, par_code, flow)
            corr = corridor_totals.setdefault(
                ckey,
                {
                    "reporter": rep_name,
                    "reporter_code": rep_code,
                    "partner": par_name,
                    "partner_code": par_code,
                    "flow": flow,
                    "value_usd": 0.0,
                },
            )
            corr["value_usd"] += usd

    shared_summary = compute_trade_summary(rows, list(bundle.mirror_comparisons))
    net_balance_usd = shared_summary["net_balance_usd"]
    total_trade_usd = shared_summary["gross_reported_both_sides_usd"]
    hhi_exp = shared_summary["exporter_hhi"]
    hhi_stats = {
        "hhi": hhi_exp["hhi_rounded"],
        "top3_share_pct": hhi_exp.get("top3_share_pct"),
        "classification": (
            "highly_concentrated"
            if (hhi_exp["hhi_rounded"] or 0) >= 2500
            else "moderately_concentrated"
            if (hhi_exp["hhi_rounded"] or 0) >= 1500
            else "unconcentrated"
            if hhi_exp["hhi_rounded"] is not None
            else "unavailable"
        ),
        "entity_count": hhi_exp["entity_count"],
    }
    cov = shared_summary["coverage"]
    observed_numeric_count = cov["observed_status_count"]
    coverage_pct = cov["observed_status_pct"] if cov["observed_status_pct"] is not None else 0.0
    usd_coverage_count = cov["usd_coverage_count"]
    usd_coverage_pct = cov["usd_coverage_pct"] if cov["usd_coverage_pct"] is not None else 0.0

    # Deterministic sorted lists
    monthly_trend = [
        {
            "period_key": p,
            "export_usd": round(vals["export"], 2),
            "import_usd": round(vals["import"], 2),
            "net_usd": round(vals["export"] - vals["import"], 2),
        }
        for p, vals in sorted(monthly_map.items())
    ]

    top_reporters = sorted(
        reporter_totals.values(),
        key=lambda x: (-x["total_usd"], x["code"]),
    )[:10]

    top_partners = sorted(
        partner_totals.values(),
        key=lambda x: (-x["total_usd"], x["code"]),
    )[:10]

    top_corridors = sorted(
        corridor_totals.values(),
        key=lambda x: (-x["value_usd"], x["reporter_code"], x["partner_code"], x["flow"]),
    )[:10]

    non_mappable_list = [
        {"label": k, "value_usd": round(v, 2)}
        for k, v in sorted(non_mappable_rows.items(), key=lambda item: (-item[1], item[0]))
    ]

    product_rows = sorted(
        product_totals.values(),
        key=lambda x: (-(x["export_usd"] + x["import_usd"]), x["code"]),
    )

    reexport_value_usd = sum(_numeric_usd(r) or 0.0 for r in reexport_rows)

    # Mirror comparisons (deterministic sort)
    mirror_rows = sorted(
        bundle.mirror_comparisons,
        key=lambda m: (
            str(m.get("period_key") or ""),
            str(m.get("reporter_entity_id") or ""),
            str(m.get("partner_entity_id") or ""),
            str(m.get("product_equivalence_key") or ""),
        ),
    )
    mirror_flagged = [m for m in mirror_rows if bool(m.get("exceeds_trigger"))]

    # Unit-value sample rows (valid + suppressed)
    unit_value_rows = sorted(
        [
            r
            for r in rows
            if r.get("implied_unit_value_usd") is not None or r.get("unit_value_suppress_reason")
        ],
        key=lambda r: (
            str(r.get("period_key") or ""),
            str(r.get("reporter_code_native") or ""),
            str(r.get("product_code_native") or ""),
            str(r.get("observation_id") or ""),
        ),
    )[:12]

    # Validation issues sorted deterministically
    val_issues = sorted(
        bundle.validation_issues,
        key=lambda v: (str(v.get("rule_id") or ""), str(v.get("observation_id") or "")),
    )

    # Catalog metadata
    sources = catalog.load_sources()
    qual_sources = [s for s in sources if s.get("module") == "qualitative"]
    blocked_sources = sorted(
        str(s.get("source_id")) for s in sources if str(s.get("status") or "").lower() == "blocked"
    )
    deferred = catalog.load_deferred_modules()
    leads = catalog.load_discovery_leads()
    formulas = catalog.load_formulas()
    taxonomy = catalog.load_taxonomy()

    stale_sources = sorted(map(str, manifest.get("stale_sources") or []))
    warnings = sorted(map(str, manifest.get("warnings") or []))

    # Chart payloads for inline Apache ECharts
    chart_payload = {
        "trend": {
            "periods": [m["period_key"] for m in monthly_trend],
            "exports": [round(m["export_usd"] / 1_000_000.0, 2) for m in monthly_trend],
            "imports": [round(m["import_usd"] / 1_000_000.0, 2) for m in monthly_trend],
        },
        "reporters": {
            "names": [r["name"] for r in reversed(top_reporters[:8])],
            "values": [round(r["total_usd"] / 1_000_000.0, 2) for r in reversed(top_reporters[:8])],
        },
        "mirror": {
            "labels": [
                f"{m.get('reporter_entity_id') or '?'}->{m.get('partner_entity_id') or '?'} ({m.get('period_key') or '?'})"
                for m in mirror_rows[:12]
            ],
            "values": [
                round(float(m.get("sym_pct_diff") or 0.0), 1)
                for m in mirror_rows[:12]
            ],
            "triggers": [bool(m.get("exceeds_trigger")) for m in mirror_rows[:12]],
        },
    }

    source_vintages = manifest.get("source_vintages") or {}
    if isinstance(source_vintages, dict):
        sorted_vintages = sorted(source_vintages.items())
    else:
        sorted_vintages = []

    row_counts = manifest.get("row_counts") or {}
    sorted_row_counts = sorted(row_counts.items()) if isinstance(row_counts, dict) else []

    status_breakdown = sorted(status_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    source_breakdown = sorted(source_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    suppress_breakdown = sorted(unit_suppress_reasons.items(), key=lambda kv: (-kv[1], kv[0]))

    primary_badge = "SYNTHETIC" if bundle.is_synthetic else bundle.data_label
    is_real_partial = (not bundle.is_synthetic) and bundle.data_label.upper() == "REAL_PARTIAL"
    coverage_summary = dict(manifest.get("coverage_summary") or {})
    sources_failed = list(coverage_summary.get("sources_failed") or [])

    return {
        "title": "Global Memory Industry Intelligence — Executive Briefing",
        "subtitle": "Auditable Bilateral Trade, Classification Integrity & Mirror Diagnostics",
        "generated_ts": generated_ts,
        "snapshot_id": bundle.snapshot_id or "none",
        "snapshot_created_ts": bundle.created_ts or "N/A",
        "manifest_sha256": manifest_sha256,
        "is_synthetic": bundle.is_synthetic,
        "is_real_partial": is_real_partial,
        "coverage_summary": coverage_summary,
        "sources_failed": sources_failed,
        "data_label": bundle.data_label,
        "primary_badge": primary_badge,
        "versions": versions,
        "banner_text": bundle.banner_meta()["banner_text"],
        "kpis": {
            "total_export_usd": _fmt_usd_m(total_export_usd),
            "total_import_usd": _fmt_usd_m(total_import_usd),
            "net_balance_usd": _fmt_usd_m(net_balance_usd),
            "total_trade_usd": _fmt_usd_m(total_trade_usd),
            "observation_count": len(rows),
            "direct_count": len(direct_rows),
            "observed_numeric_count": observed_numeric_count,
            "coverage_pct": f"{coverage_pct:.1f}%",
            "usd_coverage_count": usd_coverage_count,
            "usd_coverage_pct": f"{usd_coverage_pct:.1f}%",
            "net_balance_reason": shared_summary["net_balance_reason"],
            "mirror_valid_count": shared_summary["mirror"]["valid_pair_count"],
            "mirror_unmatched_count": shared_summary["mirror"]["unmatched_count"],
            "mirror_triggers_count": shared_summary["mirror"]["triggers_count"],
            "hhi": hhi_stats["hhi"] if hhi_stats["hhi"] is not None else "—",
            "hhi_entity_count": hhi_stats["entity_count"],
            "top3_share_pct": (
                f"{hhi_stats['top3_share_pct']:.1f}%"
                if hhi_stats.get("top3_share_pct") is not None
                else "—"
            ),
            "hhi_classification": hhi_stats["classification"],
            "period_count": len(monthly_trend),
        },
        "monthly_trend": monthly_trend,
        "top_reporters": top_reporters,
        "top_partners": top_partners,
        "top_corridors": top_corridors,
        "non_mappable_list": non_mappable_list,
        "product_rows": product_rows,
        "taxonomy_version": taxonomy.get("taxonomy_version", versions["taxonomy_version"]),
        "reexport_count": len(reexport_rows),
        "reexport_value_usd": _fmt_usd_m(reexport_value_usd),
        "unspecified_regime_count": len(unspecified_regime_rows),
        "mirror_rows": mirror_rows,
        "mirror_flagged_count": len(mirror_flagged),
        "fx_rate_count": len(bundle.fx_rates),
        "unit_valid_count": unit_valid_count,
        "unit_suppressed_count": unit_suppressed_count,
        "suppress_breakdown": suppress_breakdown,
        "incompatible_currency_count": incompatible_currency_count,
        "unit_value_rows": unit_value_rows,
        "validation_issues": val_issues,
        "quarantine_count": len(bundle.quarantine_queue),
        "status_breakdown": status_breakdown,
        "source_breakdown": source_breakdown,
        "stale_sources": stale_sources,
        "blocked_sources": blocked_sources,
        "warnings": warnings,
        "qual_sources": qual_sources,
        "qual_items_count": len(bundle.qualitative_items),
        "leads": leads,
        "deferred_modules": deferred.get("deferred_modules") or [],
        "v1_1_deferrals": deferred.get("v1_1_ux_deferrals") or [],
        "formulas": formulas,
        "sorted_vintages": sorted_vintages,
        "sorted_row_counts": sorted_row_counts,
        "chart_payload_json": _safe_json_for_script(chart_payload),
        "fmt_usd": _fmt_usd,
        "fmt_usd_m": _fmt_usd_m,
        "fmt_pct": _fmt_pct,
        "non_numeric_statuses": _NON_NUMERIC_STATUSES,
    }


def render_html_briefing(
    bundle: SnapshotBundle,
    *,
    catalog: CatalogReader | None = None,
    rows: list[dict[str, Any]] | None = None,
    generated_ts: str | None = None,
) -> str:
    """Render a self-contained, offline, 14-section Executive HTML Briefing.

    Embeds Apache ECharts inline (ZERO external CDN references) and produces
    byte-for-byte identical output for the same frozen snapshot and ``generated_ts``.
    """
    if catalog is None:
        from memory_intel.api.catalog_reader import CatalogReader

        resolved_catalog = CatalogReader()
    else:
        resolved_catalog = catalog
    resolved_rows = rows if rows is not None else _merge_rows(bundle)
    ts = (
        generated_ts.strip()
        if generated_ts and generated_ts.strip()
        else datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    )

    context = _build_context(bundle, resolved_rows, resolved_catalog, generated_ts=ts)
    context["echarts_js"] = _load_echarts_js()

    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "j2", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template("executive_briefing.html.j2")
    return template.render(**context)
