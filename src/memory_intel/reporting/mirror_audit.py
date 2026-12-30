"""Automated exporter-FOB vs importer-CIF mirror-gap reconciliation report.

Pure analytical reporting over ``mirror_comparisons`` rows produced by
``MirrorComparisonEngine``. Keeps FOB and CIF valuation bases strictly
separate and never silently averages or adjusts trade values.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from typing import Any


def _prev_month(period_key: str) -> str | None:
    text = str(period_key or "").strip()
    if len(text) != 7 or text[4] != "-":
        return None
    year_s, month_s = text[:4], text[5:]
    if not (year_s.isdigit() and month_s.isdigit()):
        return None
    year, month = int(year_s), int(month_s)
    if not 1 <= month <= 12:
        return None
    if month == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month - 1:02d}"


def _next_month(period_key: str) -> str | None:
    text = str(period_key or "").strip()
    if len(text) != 7 or text[4] != "-":
        return None
    year_s, month_s = text[:4], text[5:]
    if not (year_s.isdigit() and month_s.isdigit()):
        return None
    year, month = int(year_s), int(month_s)
    if not 1 <= month <= 12:
        return None
    if month == 12:
        return f"{year + 1:04d}-01"
    return f"{year:04d}-{month + 1:02d}"


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _basis_pair_key(row: Mapping[str, Any]) -> str:
    rep = str(row.get("reporter_basis") or "unknown").strip().upper()
    prt = str(row.get("partner_basis") or "unknown").strip().upper()
    return f"{rep} vs {prt}"


def build_mirror_audit_report(
    mirror_rows: Sequence[Mapping[str, Any]],
    *,
    snapshot_id: str | None = None,
    discrepancy_threshold_pct: float = 10.0,
    top_n: int = 20,
) -> dict[str, Any]:
    """Build a structured mirror-gap audit report without altering FOB/CIF values.

    Parameters
    ----------
    mirror_rows:
        Sequence of rows matching ``MirrorComparisonEngine.compare()`` output.
    snapshot_id:
        Optional snapshot identifier included in report metadata.
    discrepancy_threshold_pct:
        Symmetric percentage difference threshold (default ``10.0%``).
    top_n:
        Maximum number of top discrepancy rows returned.
    """
    status_counts: Counter[str] = Counter()
    basis_buckets: dict[str, dict[str, Any]] = {}
    discrepancies: list[dict[str, Any]] = []

    # Index single-sided unmatched flows to detect possible 1-month shipping/reporting lag.
    unmatched_exports: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    unmatched_imports: dict[tuple[str, str, str], set[str]] = defaultdict(set)

    valid_pairs = 0
    unmatched_export_only = 0
    unmatched_import_only = 0
    incompatible_pairs = 0

    for row in mirror_rows:
        status = str(row.get("compatibility_status") or "unknown").strip()
        status_counts[status] += 1

        rep = str(row.get("reporter_entity_id") or "").strip()
        prt = str(row.get("partner_entity_id") or "").strip()
        prod = str(row.get("product_equivalence_key") or "").strip()
        period = str(row.get("period_key") or "").strip()

        basis_key = _basis_pair_key(row)
        bucket = basis_buckets.setdefault(
            basis_key,
            {
                "basis_pair": basis_key,
                "total_rows": 0,
                "valid_pairs": 0,
                "discrepancy_count": 0,
                "exporter_sum_usd": 0.0,
                "importer_sum_usd": 0.0,
                "sum_abs_diff_usd": 0.0,
                "note": "Valuation bases kept strictly separate; NO silent FOB/CIF adjustment applied.",
            },
        )
        bucket["total_rows"] += 1

        exp_val = _safe_float(row.get("reporter_value_usd"))
        imp_val = _safe_float(row.get("partner_value_usd"))
        spd = _safe_float(row.get("sym_pct_diff"))
        abs_diff = _safe_float(row.get("abs_diff_usd"))

        if status == "valid_pair":
            valid_pairs += 1
            bucket["valid_pairs"] += 1
            if exp_val is not None:
                bucket["exporter_sum_usd"] += exp_val
            if imp_val is not None:
                bucket["importer_sum_usd"] += imp_val
            if abs_diff is not None:
                bucket["sum_abs_diff_usd"] += abs(abs_diff)
            if spd is not None and abs(spd) >= discrepancy_threshold_pct:
                bucket["discrepancy_count"] += 1
                discrepancies.append(
                    {
                        "period_key": period,
                        "corridor": f"{rep} -> {prt}",
                        "reporter_entity_id": rep,
                        "partner_entity_id": prt,
                        "product_equivalence_key": prod,
                        "basis_pair": basis_key,
                        "reporter_basis": str(row.get("reporter_basis") or "unknown").upper(),
                        "partner_basis": str(row.get("partner_basis") or "unknown").upper(),
                        "reporter_value_usd": exp_val,
                        "partner_value_usd": imp_val,
                        "abs_diff_usd": abs_diff,
                        "sym_pct_diff": spd,
                        "freight_insurance_note": row.get("freight_insurance_note"),
                        "caveats": row.get("caveats"),
                    }
                )
        elif status == "unmatched":
            if row.get("reporter_obs_id") and not row.get("partner_obs_id"):
                unmatched_export_only += 1
                unmatched_exports[(rep, prt, prod)].add(period)
            elif row.get("partner_obs_id") and not row.get("reporter_obs_id"):
                unmatched_import_only += 1
                unmatched_imports[(rep, prt, prod)].add(period)
        else:
            incompatible_pairs += 1

    # Detect potential 1-month shipping/reporting lag hints on unmatched flows.
    lag_hints: list[dict[str, Any]] = []
    for key, exp_periods in sorted(unmatched_exports.items()):
        rep, prt, prod = key
        imp_periods = unmatched_imports.get(key, set())
        if not imp_periods:
            continue
        for ep in sorted(exp_periods):
            nxt = _next_month(ep)
            prv = _prev_month(ep)
            if nxt and nxt in imp_periods:
                lag_hints.append(
                    {
                        "corridor": f"{rep} -> {prt}",
                        "product_equivalence_key": prod,
                        "export_period": ep,
                        "import_period": nxt,
                        "lag_months": 1,
                        "hint": "Exporter reports in period t while importer reports in period t+1 (possible transit/reporting lag).",
                    }
                )
            elif prv and prv in imp_periods:
                lag_hints.append(
                    {
                        "corridor": f"{rep} -> {prt}",
                        "product_equivalence_key": prod,
                        "export_period": ep,
                        "import_period": prv,
                        "lag_months": -1,
                        "hint": "Importer reports in period t-1 relative to exporter period t (check cutoff/date convention).",
                    }
                )

    discrepancies.sort(
        key=lambda d: (
            -abs(d["abs_diff_usd"] if d["abs_diff_usd"] is not None else 0.0),
            -abs(d["sym_pct_diff"] if d["sym_pct_diff"] is not None else 0.0),
            d["period_key"],
            d["corridor"],
        )
    )

    basis_splits = sorted(
        (
            {
                **b,
                "exporter_sum_usd": round(b["exporter_sum_usd"], 2),
                "importer_sum_usd": round(b["importer_sum_usd"], 2),
                "sum_abs_diff_usd": round(b["sum_abs_diff_usd"], 2),
            }
            for b in basis_buckets.values()
        ),
        key=lambda x: (-x["valid_pairs"], -x["total_rows"], x["basis_pair"]),
    )

    return {
        "snapshot_id": snapshot_id,
        "discrepancy_threshold_pct": discrepancy_threshold_pct,
        "summary": {
            "total_rows": len(mirror_rows),
            "valid_pairs": valid_pairs,
            "discrepancy_count": len(discrepancies),
            "unmatched_total": status_counts.get("unmatched", 0),
            "unmatched_export_only": unmatched_export_only,
            "unmatched_import_only": unmatched_import_only,
            "incompatible_pairs": incompatible_pairs,
            "status_counts": dict(sorted(status_counts.items())),
        },
        "valuation_basis_splits": basis_splits,
        "top_discrepancies": discrepancies[: max(0, top_n)],
        "one_month_lag_hints": lag_hints,
        "methodology_note": (
            "Exporter FOB and importer CIF figures are kept strictly separate. "
            "No freight/insurance adjustment or silent reconciliation is applied."
        ),
    }


def render_mirror_audit_markdown(report: Mapping[str, Any]) -> str:
    """Render a mirror audit report dict as concise Markdown."""
    s = report.get("summary", {})
    lines = [
        "# Mirror-Gap Reconciliation Audit Report",
        "",
        f"- **Snapshot:** `{report.get('snapshot_id') or 'unspecified'}`",
        f"- **Discrepancy Threshold:** `>= {report.get('discrepancy_threshold_pct', 10.0)}%` (`|sym_pct_diff|`)",
        f"- **Total Rows:** {s.get('total_rows', 0)} | **Valid Pairs:** {s.get('valid_pairs', 0)} | "
        f"**Flagged Discrepancies:** {s.get('discrepancy_count', 0)}",
        f"- **Unmatched:** {s.get('unmatched_total', 0)} (export-only: {s.get('unmatched_export_only', 0)}, "
        f"import-only: {s.get('unmatched_import_only', 0)}) | **Incompatible:** {s.get('incompatible_pairs', 0)}",
        "",
        f"> {report.get('methodology_note', '')}",
        "",
        "## Valuation Basis Splits (Never Silently Averaged)",
        "",
        "| Basis Pair | Total Rows | Valid Pairs | Discrepancies | Exporter Sum (USD) | Importer Sum (USD) | Sum Abs Diff (USD) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for b in report.get("valuation_basis_splits", []):
        lines.append(
            f"| {b['basis_pair']} | {b['total_rows']} | {b['valid_pairs']} | {b['discrepancy_count']} | "
            f"{b['exporter_sum_usd']:,.2f} | {b['importer_sum_usd']:,.2f} | {b['sum_abs_diff_usd']:,.2f} |"
        )
    lines.extend(
        [
            "",
            "## Top Discrepancies",
            "",
            "| Period | Corridor | Product | Basis | Exporter (USD) | Importer (USD) | Sym % Diff |",
            "|---|---|---|---|---:|---:|---:|",
        ]
    )
    top = report.get("top_discrepancies", [])
    if not top:
        lines.append("| _None_ | - | - | - | - | - | - |")
    else:
        for d in top:
            exp_s = f"{d['reporter_value_usd']:,.2f}" if d["reporter_value_usd"] is not None else "n/a"
            imp_s = f"{d['partner_value_usd']:,.2f}" if d["partner_value_usd"] is not None else "n/a"
            spd_s = f"{d['sym_pct_diff']:.2f}%" if d["sym_pct_diff"] is not None else "n/a"
            lines.append(
                f"| {d['period_key']} | {d['corridor']} | {d['product_equivalence_key']} | "
                f"{d['basis_pair']} | {exp_s} | {imp_s} | {spd_s} |"
            )

    lag_hints = report.get("one_month_lag_hints", [])
    lines.extend(["", "## 1-Month Lag Hints (Unmatched Flows)", ""])
    if not lag_hints:
        lines.append("_No 1-month lag candidates detected among unmatched flows._")
    else:
        for h in lag_hints:
            lines.append(
                f"- **{h['corridor']}** (`{h['product_equivalence_key']}`): "
                f"export `{h['export_period']}` vs import `{h['import_period']}` (lag `{h['lag_months']:+d}` mo)"
            )
    lines.append("")
    return "\n".join(lines)
