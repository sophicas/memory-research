"""Single shared calculation layer for API, dashboard, HTML briefing, and exports (M01–M07)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from memory_intel.derived.indicators import compute_hhi, compute_net_trade

_OBSERVED_STATUSES = frozenset({"observed_positive", "observed_true_zero"})
_WORLD_CODES = frozenset({"0", "WLD", "WORLD", "TOTAL"})
_NON_MAPPABLE_CODES = frozenset({"0", "899", "WLD", "WORLD", "AREAS_NES", "CONF", "CONFIDENTIAL", "UNKNOWN", "EU_AGG"})


def _row_usd(row: Mapping[str, Any]) -> float | None:
    st = str(row.get("quality_status") or row.get("observation_status") or "").strip().lower()
    if st not in _OBSERVED_STATUSES:
        return None
    val = row.get("canonical_usd_value")
    if val is None:
        val = row.get("source_usd_value")
    if val is None:
        return None
    return float(val)


def _is_world_row(row: Mapping[str, Any]) -> bool:
    pcode = str(row.get("partner_code_native") or "").strip().upper()
    pent = str(row.get("partner_entity_id") or "").strip().upper()
    return pcode in _WORLD_CODES or pent in _WORLD_CODES


def _is_non_mappable_partner(row: Mapping[str, Any]) -> bool:
    pcode = str(row.get("partner_code_native") or "").strip().upper()
    pent = str(row.get("partner_entity_id") or "").strip().upper()
    return pcode in _NON_MAPPABLE_CODES or pent in _NON_MAPPABLE_CODES


def resolve_disjoint_rows(
    rows: Sequence[Mapping[str, Any]],
    *,
    regime_mode: str = "direct",
    include_reexports: bool = False,
) -> tuple[list[Mapping[str, Any]], list[dict[str, str]]]:
    """Resolve overlapping World/partner and direct/inclusive regime rows before summing (M02).

    Returns ``(eligible_rows, exclusions)`` where every excluded row carries an explicit reason.
    """
    exclusions: list[dict[str, str]] = []

    # Resolve geography after regime filtering so an ineligible row cannot
    # displace a valid total. Keep a single partner level per reporting slice.
    def scope(row: Mapping[str, Any]) -> tuple[str, ...]:
        return tuple(str(row.get(k) or "") for k in (
            "source_id", "reporter_code_native", "reporter_entity_id", "period_key",
            "frequency", "product_code_native", "flow_code", "classification_revision",
        ))

    def level(row: Mapping[str, Any]) -> int:
        code = str(row.get("partner_code_native") or "").upper()
        if _is_world_row(row):
            return 2
        if code in {"EXT_EU27_2020", "INT_EU27_2020", "EXT_EU", "INT_EU"} or code.startswith(("EXT_", "INT_")):
            return 1
        return 0

    # Detect corridors with both direct_only and includes_re_export rows.
    regime_present: dict[tuple[str, str, str, str, str, str], set[str]] = defaultdict(set)
    for row in rows:
        flow = str(row.get("flow_code") or "").strip().lower()
        if flow not in {"export", "import", "re_export"}:
            continue
        rkey = (
            str(row.get("reporter_entity_id") or row.get("reporter_code_native") or ""),
            str(row.get("partner_entity_id") or row.get("partner_code_native") or ""),
            str(row.get("period_key") or ""),
            str(row.get("product_code_native") or ""),
            "export" if flow in {"export", "re_export"} else flow,
            str(row.get("source_id") or ""),
        )
        ind = str(row.get("re_export_indicator") or "unspecified").strip().lower()
        regime_present[rkey].add(ind)

    eligible: list[Mapping[str, Any]] = []
    for row in rows:
        oid = str(row.get("observation_id") or "")
        flow = str(row.get("flow_code") or "").strip().lower()
        ind = str(row.get("re_export_indicator") or "unspecified").strip().lower()

        if flow == "total_trade" or ind == "aggregate_only":
            exclusions.append({"observation_id": oid, "reason": "aggregate_only_total_trade"})
            continue

        rkey = (
            str(row.get("reporter_entity_id") or row.get("reporter_code_native") or ""),
            str(row.get("partner_entity_id") or row.get("partner_code_native") or ""),
            str(row.get("period_key") or ""),
            str(row.get("product_code_native") or ""),
            "export" if flow in {"export", "re_export"} else flow,
            str(row.get("source_id") or ""),
        )
        regimes = regime_present.get(rkey, set())
        effective_inclusive = include_reexports or regime_mode == "inclusive"

        if not effective_inclusive:
            # Direct mode: keep direct_only / unspecified; drop re_export_only and includes_re_export.
            if flow == "re_export" or ind == "re_export_only":
                exclusions.append({"observation_id": oid, "reason": "re_export_excluded_in_direct_mode"})
                continue
            if ind == "includes_re_export":
                exclusions.append({"observation_id": oid, "reason": "inclusive_total_excluded_in_direct_mode"})
                continue
        else:
            # Inclusive mode: prefer published includes_re_export total; otherwise sum disjoint components once.
            if "includes_re_export" in regimes and ind in {"direct_only", "re_export_only"}:
                exclusions.append({"observation_id": oid, "reason": "component_excluded_in_favor_of_inclusive_total"})
                continue

        eligible.append(row)

    # Older snapshots may contain both EU and member reporters. The
    # default Comext view uses members; explicit reporter filters run first.
    aggregates = {"EU", "EU27", "EU27_2020", "EU_AGG"}
    def comext_reporter(row: Mapping[str, Any]) -> str:
        if row.get("source_id") != "trade_eurostat_comext":
            return ""
        return str(row.get("reporter_code_native") or "").upper()

    member_view = any(
        code and code not in aggregates for code in map(comext_reporter, eligible)
    )
    preferred: dict[tuple[str, ...], int] = {}
    for row in eligible:
        key = scope(row)
        preferred[key] = min(preferred.get(key, 2), level(row))
    selected: list[Mapping[str, Any]] = []
    for row in eligible:
        if member_view and comext_reporter(row) in aggregates:
            exclusions.append({"observation_id": str(row.get("observation_id") or ""),
                               "reason": "eu_reporter_overlaps_member_view"})
        elif level(row) > preferred[scope(row)]:
            exclusions.append({
                "observation_id": str(row.get("observation_id") or ""),
                "reason": "world_total_overlaps_disjoint_partners" if level(row) == 2
                else "eu_partition_overlaps_partner_detail",
            })
        else:
            selected.append(row)

    # Deduplicate overlapping HS parent/child codes (e.g., HS6 parent alongside
    # HS8/HS10 children in trade_sg_singstat) per reporting/partner/regime/HS6 scope.
    # Prefer the finest disjoint child codes and preserve native product codes.
    def hs_scope(row: Mapping[str, Any]) -> tuple[str, ...]:
        code = str(row.get("product_code_native") or "").strip()
        hs6 = code[:6] if len(code) >= 6 else code
        return (
            str(row.get("source_id") or ""),
            str(row.get("reporter_code_native") or ""),
            str(row.get("reporter_entity_id") or ""),
            str(row.get("partner_code_native") or ""),
            str(row.get("partner_entity_id") or ""),
            str(row.get("period_key") or ""),
            str(row.get("frequency") or ""),
            str(row.get("flow_code") or "").strip().lower(),
            str(row.get("customs_regime") or "unspecified").strip().lower(),
            str(row.get("re_export_indicator") or "unspecified").strip().lower(),
            str(row.get("classification_revision") or ""),
            hs6,
        )

    codes_by_hs_scope: dict[tuple[str, ...], set[str]] = defaultdict(set)
    for row in selected:
        code = str(row.get("product_code_native") or "").strip()
        if code:
            codes_by_hs_scope[hs_scope(row)].add(code)

    deduped: list[Mapping[str, Any]] = []
    for row in selected:
        code = str(row.get("product_code_native") or "").strip()
        if code:
            scope_codes = codes_by_hs_scope[hs_scope(row)]
            if any(len(other) > len(code) and other.startswith(code) for other in scope_codes):
                exclusions.append({
                    "observation_id": str(row.get("observation_id") or ""),
                    "reason": "hs_parent_overlaps_disjoint_children",
                })
                continue
        deduped.append(row)
    return deduped, exclusions


def compute_coverage_counts(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Separate observation status coverage from canonical USD conversion coverage (M06)."""
    total = len(rows)
    if total == 0:
        return {
            "total_rows": 0,
            "observed_status_count": 0,
            "observed_status_pct": None,
            "usd_coverage_count": 0,
            "usd_coverage_pct": None,
            "coverage_status": "unavailable",
        }
    obs_count = 0
    usd_count = 0
    for row in rows:
        st = str(row.get("quality_status") or row.get("observation_status") or "").strip().lower()
        if st in _OBSERVED_STATUSES:
            obs_count += 1
            if _row_usd(row) is not None:
                usd_count += 1
    return {
        "total_rows": total,
        "observed_status_count": obs_count,
        "observed_status_pct": round(100.0 * obs_count / total, 1),
        "usd_coverage_count": usd_count,
        "usd_coverage_pct": round(100.0 * usd_count / total, 1),
        "coverage_status": "available",
    }


def compute_mirror_counts(
    mirror_comparisons: Sequence[Mapping[str, Any]],
    *,
    trigger_threshold_pct: float = 10.0,
) -> dict[str, Any]:
    """Count valid, incompatible, unmatched mirror records and eligible triggers separately (M07)."""
    valid_count = 0
    incompatible_count = 0
    unmatched_count = 0
    eligible_trigger_denom = 0
    triggers_count = 0

    for item in mirror_comparisons:
        status = str(item.get("compatibility_status") or item.get("status") or "").strip().lower()
        if status == "unmatched" or (
            not item.get("partner_obs_id") and not status.startswith("incompatible")
        ):
            unmatched_count += 1
            continue
        if status.startswith("incompatible") or not item.get("flow_compatible", True):
            incompatible_count += 1
            continue
        # Valid comparable pair
        valid_count += 1
        sym_diff = item.get("sym_pct_diff")
        if sym_diff is not None:
            # Zero-vs-zero produces sym_pct_diff=None, so it is excluded from trigger denominator.
            eligible_trigger_denom += 1
            if bool(item.get("exceeds_trigger")) or abs(float(sym_diff)) >= trigger_threshold_pct:
                triggers_count += 1

    trigger_rate_pct = (
        round(100.0 * triggers_count / eligible_trigger_denom, 1)
        if eligible_trigger_denom > 0
        else None
    )
    return {
        "valid_pair_count": valid_count,
        "incompatible_count": incompatible_count,
        "unmatched_count": unmatched_count,
        "eligible_trigger_count": eligible_trigger_denom,
        "triggers_count": triggers_count,
        "trigger_rate_pct": trigger_rate_pct,
        "trigger_threshold_pct": float(trigger_threshold_pct),
    }


def compute_trade_summary(
    rows: Sequence[Mapping[str, Any]],
    mirror_comparisons: Sequence[Mapping[str, Any]],
    *,
    regime_mode: str = "direct",
    include_reexports: bool = False,
    mirror_trigger_pct: float = 10.0,
) -> dict[str, Any]:
    """Shared summary used by API, dashboard, and offline HTML briefing (M01, M02, M04, M06, M07)."""
    coverage = compute_coverage_counts(rows)
    mirror_counts = compute_mirror_counts(
        mirror_comparisons, trigger_threshold_pct=mirror_trigger_pct
    )
    eligible_rows, exclusions = resolve_disjoint_rows(
        rows, regime_mode=regime_mode, include_reexports=include_reexports
    )

    export_usd = 0.0
    import_usd = 0.0
    has_export = False
    has_import = False
    export_reporters: set[str] = set()
    import_reporters: set[str] = set()
    export_by_rep: list[dict[str, Any]] = []
    import_by_rep: list[dict[str, Any]] = []

    for row in eligible_rows:
        val = _row_usd(row)
        if val is None:
            continue
        flow = str(row.get("flow_code") or "").strip().lower()
        rep_id = str(row.get("reporter_entity_id") or row.get("reporter_code_native") or "").strip()
        if flow == "export":
            export_usd += val
            has_export = True
            export_reporters.add(rep_id)
            if val > 0 and not _is_non_mappable_partner(row):
                export_by_rep.append({"entity_id": rep_id, "canonical_usd_value": val})
        elif flow == "import":
            import_usd += val
            has_import = True
            import_reporters.add(rep_id)
            if val > 0 and not _is_non_mappable_partner(row):
                import_by_rep.append({"entity_id": rep_id, "canonical_usd_value": val})

    # M01: net balance valid ONLY for a single reporter with BOTH observed sides.
    all_reporters = export_reporters | import_reporters
    if has_export and has_import and len(all_reporters) == 1:
        net_balance_usd = compute_net_trade(export_usd, import_usd)
        net_balance_reason = None
    elif not has_export or not has_import:
        net_balance_usd = None
        net_balance_reason = "missing_matching_direction"
    else:
        net_balance_usd = None
        net_balance_reason = "mixed_reporters_mirror_gap_not_balance"

    # M04: explicit single-flow reporter HHI (never mix exports and imports together).
    exporter_hhi = compute_hhi(export_by_rep, entity_key="entity_id", value_key="canonical_usd_value")
    importer_hhi = compute_hhi(import_by_rep, entity_key="entity_id", value_key="canonical_usd_value")

    return {
        "gross_reported_both_sides_usd": round(export_usd + import_usd, 2),
        "gross_total_label": "Gross reported values, both sides",
        "export_usd": round(export_usd, 2) if has_export else None,
        "import_usd": round(import_usd, 2) if has_import else None,
        "net_balance_usd": round(net_balance_usd, 2) if net_balance_usd is not None else None,
        "net_balance_reason": net_balance_reason,
        "coverage": coverage,
        "mirror": mirror_counts,
        "exporter_hhi": exporter_hhi,
        "importer_hhi": importer_hhi,
        "exclusions": exclusions,
    }


def build_calendar_small_multiples(
    rows: Sequence[Mapping[str, Any]],
    *,
    requested_periods: Iterable[str] | None = None,
    max_entities: int = 8,
) -> list[dict[str, Any]]:
    """Build small-multiples series preserving null gaps and status reasons (M03).

    Never substitutes 0.0 for confidential, missing, stale, or absent periods.
    Retains zero-only reporters in the population.
    """
    period_set: set[str] = set(requested_periods or [])
    entity_totals: dict[str, float] = defaultdict(float)
    entity_seen: set[str] = set()
    cell_values: dict[tuple[str, str], float] = {}
    cell_status: dict[tuple[str, str], str] = {}

    for row in rows:
        rep = str(row.get("reporter_name_native") or row.get("reporter_code_native") or "Unknown")
        period = str(row.get("period_key") or "").strip()
        if not period:
            continue
        period_set.add(period)
        entity_seen.add(rep)
        st = str(row.get("quality_status") or row.get("observation_status") or "missing").strip().lower()
        val = _row_usd(row)
        key = (rep, period)
        if val is not None:
            cell_values[key] = cell_values.get(key, 0.0) + val
            cell_status[key] = "observed_positive" if cell_values[key] > 0 else "observed_true_zero"
            entity_totals[rep] += val
        elif key not in cell_values:
            cell_status[key] = st

    sorted_periods = sorted(period_set)
    ordered_entities = sorted(entity_seen, key=lambda e: (-entity_totals.get(e, 0.0), e))[:max_entities]

    series_out: list[dict[str, Any]] = []
    for rep in ordered_entities:
        pts: list[dict[str, Any]] = []
        for p in sorted_periods:
            key = (rep, p)
            if key in cell_values:
                pts.append(
                    {
                        "period_key": p,
                        "value_usd": round(cell_values[key], 2),
                        "status": cell_status[key],
                        "reason": None,
                    }
                )
            else:
                st = cell_status.get(key, "missing")
                pts.append(
                    {
                        "period_key": p,
                        "value_usd": None,
                        "status": st,
                        "reason": f"no_usable_usd_value:{st}",
                    }
                )
        series_out.append({"entity": rep, "series": pts})
    return series_out
