"""All 21 validation rules (VR-01..VR-21) per docs/methodology/validation.md & config/app.yaml."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from memory_intel.core.constants import (
    NON_NUMERIC_STATUSES,
    OBSERVATION_STATUS_SET,
    OBSERVED_NUMERIC_STATUSES,
    VALID_CLASSIFICATION_SYSTEMS,
    VALID_FLOW_CODES,
    VALID_FREQUENCIES,
    VALID_INCOTERM_BASES,
    VALID_QUANTITY_UNITS,
    VALID_VALUATION_BASES,
    build_geo_lookup,
    load_app_config,
    load_boundary_map,
    load_concordance,
    load_geography_entities,
    load_product_taxonomy,
)
from memory_intel.derived.indicators import sym_pct_diff
from memory_intel.mirror.engine import MirrorComparisonEngine, MirrorEngineConfig
from memory_intel.validation.quarantine import QuarantineQueue, ValidationIssue

_REQUIRED_ID_FIELDS: tuple[str, ...] = (
    "reporter_code_native",
    "partner_code_native",
    "flow_code",
    "period_key",
    "frequency",
    "product_code_native",
    "classification_system",
    "classification_revision",
    "source_publisher",
    "dataset_name",
    "source_url",
    "retrieval_ts_utc",
    "vintage_id",
    "licence_status",
    "quality_status",
)

_PERIOD_MONTHLY_RE = re.compile(r"^\d{4}-(?:0[1-9]|1[0-2])$")
_PERIOD_ANNUAL_RE = re.compile(r"^\d{4}$")
_PERIOD_QUARTERLY_RE = re.compile(r"^\d{4}-Q[1-4]$")
_ISO_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_PRODUCT_CODE_RE = re.compile(r"^[A-Za-z0-9.]{4,12}$")

_QUARANTINE_SEVERITIES = frozenset({"error", "quarantine"})


@dataclass(frozen=True)
class ValidationThresholds:
    """Locked validation thresholds loaded from ``config/app.yaml``."""

    annual_vs_months_pct: float = 5.0
    mirror_discrepancy_pct: float = 10.0
    extreme_mom_pct: float = 50.0
    extreme_yoy_pct: float = 100.0
    extreme_min_value_usd: float = 1_000_000.0
    stale_lag_grace_days: int = 15

    @classmethod
    def from_app_config(cls, app_cfg: Mapping[str, Any] | None = None) -> ValidationThresholds:
        cfg = app_cfg if app_cfg is not None else load_app_config()
        t = cfg.get("validation_thresholds", {})
        return cls(
            annual_vs_months_pct=float(t.get("annual_vs_months_pct", 5.0)),
            mirror_discrepancy_pct=float(t.get("mirror_discrepancy_pct", 10.0)),
            extreme_mom_pct=float(t.get("extreme_mom_pct", 50.0)),
            extreme_yoy_pct=float(t.get("extreme_yoy_pct", 100.0)),
            extreme_min_value_usd=float(t.get("extreme_min_value_usd", 1_000_000.0)),
            stale_lag_grace_days=int(t.get("stale_lag_grace_days", 15)),
        )


@dataclass
class ValidationResult:
    """Aggregated output of running VR-01..VR-21 on an observation batch."""

    issues: list[ValidationIssue] = field(default_factory=list)
    quarantine_queue: QuarantineQueue = field(default_factory=QuarantineQueue)
    flagged_by_obs_id: dict[str, list[str]] = field(default_factory=dict)
    mirror_comparisons: list[dict[str, Any]] = field(default_factory=list)

    @property
    def rules_triggered(self) -> set[str]:
        return {issue.rule_id for issue in self.issues}

    @property
    def has_blocking_errors(self) -> bool:
        return any(issue.severity == "error" for issue in self.issues)

    def summary(self) -> dict[str, Any]:
        by_rule: dict[str, int] = defaultdict(int)
        by_severity: dict[str, int] = defaultdict(int)
        for issue in self.issues:
            by_rule[issue.rule_id] += 1
            by_severity[issue.severity] += 1
        return {
            "total_issues": len(self.issues),
            "quarantined_count": len(self.quarantine_queue),
            "by_rule": dict(sorted(by_rule.items())),
            "by_severity": dict(sorted(by_severity.items())),
        }


def _obs_usd_value(obs: Mapping[str, Any]) -> float | None:
    for key in ("canonical_usd_value", "source_usd_value", "derived_usd_value"):
        val = obs.get(key)
        if val is not None:
            return float(val)
    if str(obs.get("native_currency") or "").upper() == "USD" and obs.get("native_value") is not None:
        return float(obs["native_value"])
    return None


def _natural_key(obs: Mapping[str, Any], *, include_vintage: bool = True) -> tuple[str, ...]:
    base = (
        str(obs.get("source_id") or ""),
        str(obs.get("reporter_code_native") or ""),
        str(obs.get("partner_code_native") or ""),
        str(obs.get("flow_code") or ""),
        str(obs.get("period_key") or ""),
        str(obs.get("frequency") or ""),
        str(obs.get("product_code_native") or ""),
        str(obs.get("customs_regime") or ""),
        str(obs.get("re_export_indicator") or ""),
        str(obs.get("incoterm_basis") or ""),
    )
    if include_vintage:
        return (str(obs.get("vintage_id") or ""), *base)
    return base


def _series_key(obs: Mapping[str, Any]) -> tuple[str, ...]:
    return (
        str(obs.get("source_id") or ""),
        str(obs.get("reporter_code_native") or ""),
        str(obs.get("partner_code_native") or ""),
        str(obs.get("flow_code") or ""),
        str(obs.get("product_code_native") or ""),
        str(obs.get("classification_revision") or ""),
    )


def _target_key(obs: Mapping[str, Any]) -> str:
    return "|".join(
        [
            str(obs.get("reporter_code_native") or "?"),
            str(obs.get("partner_code_native") or "?"),
            str(obs.get("product_code_native") or "?"),
            str(obs.get("period_key") or "?"),
            str(obs.get("flow_code") or "?"),
        ]
    )


def _prev_month(period_key: str) -> str | None:
    if not _PERIOD_MONTHLY_RE.match(period_key):
        return None
    year, month = int(period_key[:4]), int(period_key[5:7])
    return f"{year - 1:04d}-12" if month == 1 else f"{year:04d}-{month - 1:02d}"


def _prev_year_period(period_key: str) -> str | None:
    if _PERIOD_MONTHLY_RE.match(period_key):
        return f"{int(period_key[:4]) - 1:04d}-{period_key[5:7]}"
    if _PERIOD_ANNUAL_RE.match(period_key):
        return f"{int(period_key) - 1:04d}"
    return None


def check_stale_lag(
    publication_date: str | date | None,
    expected_lag_days: int,
    *,
    reference_date: date | None = None,
    grace_days: int = 15,
) -> bool:
    """Return True if elapsed days since publication exceed ``expected_lag_days + grace_days``."""
    if publication_date is None:
        return False
    pub = (
        date.fromisoformat(str(publication_date)[:10])
        if not isinstance(publication_date, date)
        else publication_date
    )
    ref = reference_date or datetime.now(UTC).date()
    return (ref - pub).days > (expected_lag_days + grace_days)


class ValidationEngine:
    """Executes all 21 validation rules (VR-01..VR-21) without silently dropping bad rows."""

    def __init__(
        self,
        thresholds: ValidationThresholds | None = None,
        *,
        entities_cfg: dict[str, Any] | None = None,
        boundary_map_cfg: dict[str, Any] | None = None,
        taxonomy_cfg: dict[str, Any] | None = None,
        concordance_rows: list[dict[str, str]] | None = None,
        reference_date: date | None = None,
    ) -> None:
        self.thresholds = thresholds or ValidationThresholds.from_app_config()
        self._entities_cfg = entities_cfg if entities_cfg is not None else load_geography_entities()
        self._boundary_cfg = boundary_map_cfg if boundary_map_cfg is not None else load_boundary_map()
        self._taxonomy_cfg = taxonomy_cfg if taxonomy_cfg is not None else load_product_taxonomy()
        self._concordance_rows = (
            concordance_rows if concordance_rows is not None else load_concordance()
        )
        self._geo_lookup = build_geo_lookup(self._entities_cfg)
        self._reference_date = reference_date or datetime.now(UTC).date()

        # Known taxonomy codes from product_taxonomy_v1.yaml and concordance CSV.
        self._known_product_codes: set[str] = set()
        for node in self._taxonomy_cfg.get("hierarchy", []):
            self._known_product_codes.update(str(c) for c in node.get("hs2022_codes", []))
            for child in node.get("children", []):
                self._known_product_codes.update(str(c) for c in child.get("hs2022_codes", []))
        for row in self._concordance_rows:
            code = str(row.get("original_code") or "").strip()
            if code and code != "UNRESOLVED":
                self._known_product_codes.add(code)

        # Historical boundary entity IDs (e.g., EU_28) that represent structural breaks.
        self._boundary_break_ids: dict[str, dict[str, Any]] = {}
        for mapping in self._boundary_cfg.get("mappings", []):
            src_id = str(mapping.get("source_entity_id") or "")
            if mapping.get("method") == "flag_structural_break_do_not_split":
                self._boundary_break_ids[src_id] = mapping

        self._mirror_engine = MirrorComparisonEngine(
            config=MirrorEngineConfig(
                discrepancy_threshold_pct=self.thresholds.mirror_discrepancy_pct,
                keep_fob_cif_separate=True,
            ),
            geo_lookup=self._geo_lookup,
        )

    def validate_batch(
        self,
        observations: Sequence[Mapping[str, Any]],
        *,
        prior_observations: Sequence[Mapping[str, Any]] = (),
        derived_by_obs_id: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> ValidationResult:
        """Run all 21 rules (VR-01..VR-21) across ``observations``."""
        result = ValidationResult()
        flags_map: dict[str, set[str]] = defaultdict(set)

        def emit(
            rule_id: str,
            severity: str,
            message: str,
            obs: Mapping[str, Any] | None = None,
            *,
            target_key: str | None = None,
            expected_value: str | None = None,
            actual_value: str | None = None,
        ) -> None:
            obs_id = str(obs["observation_id"]) if obs and obs.get("observation_id") else None
            src_id = str(obs["source_id"]) if obs and obs.get("source_id") else None
            tkey = target_key if target_key is not None else (_target_key(obs) if obs else "")
            issue = ValidationIssue(
                rule_id=rule_id,
                severity=severity,
                message=message,
                source_id=src_id,
                observation_id=obs_id,
                target_key=tkey,
                expected_value=expected_value,
                actual_value=actual_value,
            )
            result.issues.append(issue)
            if obs_id:
                flags_map[obs_id].add(rule_id)
            if severity in _QUARANTINE_SEVERITIES:
                result.quarantine_queue.enqueue(issue)

        def _is_known_geo(code: str, name: str) -> bool:
            return (
                code in self._geo_lookup
                or code.upper() in self._geo_lookup
                or name in self._geo_lookup
                or name.upper() in self._geo_lookup
            )

        # ---- Row-level checks: VR-01..VR-03, VR-05..VR-10, VR-12..VR-13, VR-20 (boundary) ----
        for obs in observations:
            obs_id = obs.get("observation_id")
            derived = (
                derived_by_obs_id.get(str(obs_id))
                if derived_by_obs_id and obs_id
                else None
            )

            # VR-01: Required identifiers
            missing_ids = [
                f for f in _REQUIRED_ID_FIELDS if obs.get(f) is None or str(obs.get(f)).strip() == ""
            ]
            if missing_ids:
                emit(
                    "VR-01",
                    "error",
                    f"Missing required identifier(s): {', '.join(missing_ids)}",
                    obs,
                    expected_value="all 15 required identifiers non-empty",
                    actual_value=f"missing={missing_ids}",
                )

            # VR-02: Period format & future-date check
            period_key = str(obs.get("period_key") or "").strip()
            freq = str(obs.get("frequency") or "").strip()
            period_valid = False
            if freq == "M" and _PERIOD_MONTHLY_RE.match(period_key):
                yr, mo = int(period_key[:4]), int(period_key[5:7])
                period_valid = (yr, mo) <= (self._reference_date.year, self._reference_date.month)
            elif freq == "A" and _PERIOD_ANNUAL_RE.match(period_key):
                yr = int(period_key)
                period_valid = yr <= self._reference_date.year
            elif freq == "Q" and _PERIOD_QUARTERLY_RE.match(period_key):
                yr = int(period_key[:4])
                period_valid = yr <= self._reference_date.year
            elif _PERIOD_MONTHLY_RE.match(period_key) or _PERIOD_ANNUAL_RE.match(period_key):
                # Format valid even if frequency is invalid (VR-03 handles frequency mismatch).
                yr = int(period_key[:4])
                period_valid = yr <= self._reference_date.year

            if not period_valid:
                emit(
                    "VR-02",
                    "error",
                    f"Invalid or future period_key {period_key!r} for frequency {freq!r}",
                    obs,
                    expected_value="YYYY-MM (M) or YYYY (A), not in future",
                    actual_value=f"{period_key} ({freq})",
                )

            # VR-03: Frequency validity and consistency with period_key
            freq_ok = freq in VALID_FREQUENCIES and (
                (freq == "M" and bool(_PERIOD_MONTHLY_RE.match(period_key)))
                or (freq == "A" and bool(_PERIOD_ANNUAL_RE.match(period_key)))
                or (freq == "Q" and bool(_PERIOD_QUARTERLY_RE.match(period_key)))
            )
            if not freq_ok:
                emit(
                    "VR-03",
                    "error",
                    f"Invalid frequency {freq!r} or mismatch with period_key {period_key!r}",
                    obs,
                    expected_value="M<->YYYY-MM, A<->YYYY, Q<->YYYY-Q#",
                    actual_value=f"freq={freq!r}, period={period_key!r}",
                )

            # VR-05: Reporter code known in config/geography/entities.yaml
            rep_code = str(obs.get("reporter_code_native") or "").strip()
            rep_name = str(obs.get("reporter_name_native") or "").strip()
            if rep_code and not _is_known_geo(rep_code, rep_name):
                emit(
                    "VR-05",
                    "quarantine",
                    f"Unmapped reporter code {rep_code!r} ({rep_name!r})",
                    obs,
                    expected_value="code/name in config/geography/entities.yaml",
                    actual_value=f"{rep_code} ({rep_name})",
                )

            # VR-06: Partner code known in config/geography/entities.yaml
            prt_code = str(obs.get("partner_code_native") or "").strip()
            prt_name = str(obs.get("partner_name_native") or "").strip()
            known_bucket = obs.get("source_id") == "trade_eurostat_comext" and (
                prt_code.startswith(("EXT_", "INT_")) or prt_code in {"QP", "QS", "QV", "QW"}
            )
            if prt_code and not known_bucket and not _is_known_geo(prt_code, prt_name):
                emit(
                    "VR-06",
                    "quarantine",
                    f"Unmapped partner code {prt_code!r} ({prt_name!r})",
                    obs,
                    expected_value="code/name in config/geography/entities.yaml",
                    actual_value=f"{prt_code} ({prt_name})",
                )

            # VR-07: Product code format & taxonomy check (keep 852351 separate from 854232)
            prod_code = str(obs.get("product_code_native") or "").strip()
            if not _PRODUCT_CODE_RE.match(prod_code) or prod_code not in self._known_product_codes:
                emit(
                    "VR-07",
                    "quarantine",
                    f"Unknown or malformed product code {prod_code!r} (not in taxonomy/concordance)",
                    obs,
                    expected_value=f"one of {sorted(self._known_product_codes)}",
                    actual_value=prod_code,
                )
            elif prod_code == "852351" and derived and derived.get("harmonised_product_id") in (
                "memory_ic",
                "memory_ic_unclassified",
            ):
                emit(
                    "VR-07",
                    "quarantine",
                    "SSD code 852351 must never be mapped into Memory IC (854232) totals",
                    obs,
                    expected_value="ssd",
                    actual_value=str(derived.get("harmonised_product_id")),
                )

            # VR-08: Classification system/revision & HS2022 period-break check
            cls_sys = str(obs.get("classification_system") or "").strip()
            cls_rev = str(obs.get("classification_revision") or "").strip()
            year_int = int(period_key[:4]) if len(period_key) >= 4 and period_key[:4].isdigit() else None
            if cls_sys not in VALID_CLASSIFICATION_SYSTEMS or not cls_rev or cls_rev == "unknown":
                emit(
                    "VR-08",
                    "quarantine",
                    f"Undeclared or invalid classification ({cls_sys!r} / {cls_rev!r})",
                    obs,
                    expected_value="known classification_system and revision",
                    actual_value=f"{cls_sys}/{cls_rev}",
                )
            elif year_int is not None and year_int < 2022 and cls_rev == "HS2022":
                emit(
                    "VR-08",
                    "warning",
                    f"HS2022 revision tagged on pre-2022 period {period_key!r} (structural break risk)",
                    obs,
                    expected_value="HS2017/pre-break for <2022",
                    actual_value=f"{cls_rev} on {period_key}",
                )

            # VR-09: Flow validity & re-export/unspecified regime badge
            flow = str(obs.get("flow_code") or "").strip()
            re_exp = str(obs.get("re_export_indicator") or "").strip()
            if flow not in VALID_FLOW_CODES:
                emit(
                    "VR-09",
                    "error",
                    f"Invalid flow_code {flow!r}",
                    obs,
                    expected_value=f"one of {sorted(VALID_FLOW_CODES)}",
                    actual_value=flow,
                )
            elif flow == "unspecified" or (flow == "export" and re_exp == "includes_re_export"):
                emit(
                    "VR-09",
                    "warning",
                    f"Flow/re-export regime needs badge: flow={flow!r}, re_export_indicator={re_exp!r}",
                    obs,
                    expected_value="direct_only or explicit re_export",
                    actual_value=f"{flow}/{re_exp}",
                )

            # VR-10: Currency ISO 4217 & missing FX check
            native_val = obs.get("native_value")
            native_ccy = obs.get("native_currency")
            source_usd = obs.get("source_usd_value")
            derived_status = str(derived.get("quality_status")) if derived else None
            obs_status = str(obs.get("quality_status") or "")
            if native_val is not None and (
                not native_ccy or not _ISO_CURRENCY_RE.match(str(native_ccy))
            ):
                emit(
                    "VR-10",
                    "error",
                    f"Invalid or missing ISO 4217 native_currency {native_ccy!r} with non-null native_value",
                    obs,
                    expected_value="3-letter uppercase ISO 4217 code",
                    actual_value=str(native_ccy),
                )
            elif (
                derived_status == "incompatible_currency"
                or obs_status == "incompatible_currency"
                or (
                    native_val is not None
                    and native_ccy
                    and str(native_ccy) != "USD"
                    and source_usd is None
                    and obs.get("derived_usd_value") is None
                    and (derived is None or derived.get("canonical_usd_value") is None)
                )
            ):
                emit(
                    "VR-10",
                    "warning",
                    f"Missing period-average FX rate for {native_ccy!r} in {period_key!r} (no carry-forward)",
                    obs,
                    expected_value="exact period-matched ECB/BIS FX",
                    actual_value="missing_fx -> incompatible_currency",
                )

            # VR-11 (row-level): invalid/unknown unit or non-positive/missing qty when unit present
            qty1 = obs.get("quantity_1")
            unit1 = obs.get("quantity_1_unit")
            if unit1 is not None and str(unit1).strip().lower() not in (*VALID_QUANTITY_UNITS, "100kg"):
                emit(
                    "VR-11",
                    "warning",
                    f"Non-canonical or unknown quantity_1_unit {unit1!r}; unit value suppressed",
                    obs,
                    expected_value=f"one of {sorted(VALID_QUANTITY_UNITS)}",
                    actual_value=str(unit1),
                )
            elif qty1 is not None and float(qty1) <= 0:
                emit(
                    "VR-11",
                    "warning",
                    f"Non-positive quantity_1 ({qty1}); implied unit value suppressed",
                    obs,
                    expected_value="quantity_1 > 0",
                    actual_value=str(qty1),
                )

            # VR-12: Valuation & incoterm basis explicitly recorded
            val_basis = str(obs.get("valuation_basis") or "").strip()
            incoterm = str(obs.get("incoterm_basis") or "").strip()
            if val_basis not in VALID_VALUATION_BASES or incoterm not in VALID_INCOTERM_BASES:
                emit(
                    "VR-12",
                    "warning",
                    f"Invalid valuation/incoterm basis: {val_basis!r} / {incoterm!r}",
                    obs,
                    expected_value="valid valuation_basis and incoterm_basis",
                    actual_value=f"{val_basis}/{incoterm}",
                )
            elif val_basis == "unknown" or incoterm in {"unknown", "mixed"}:
                emit(
                    "VR-12",
                    "warning",
                    f"Unspecified or mixed valuation basis ({val_basis}/{incoterm})",
                    obs,
                    expected_value="explicit FOB/CIF/FAS basis",
                    actual_value=f"{val_basis}/{incoterm}",
                )

            # VR-13: Missingness semantics (non-observed statuses must not carry numeric values)
            if obs_status not in OBSERVATION_STATUS_SET:
                emit(
                    "VR-13",
                    "warning",
                    f"Unrecognized quality_status {obs_status!r}",
                    obs,
                    expected_value="one of 17 canonical observation_status states",
                    actual_value=obs_status,
                )
            elif obs_status in NON_NUMERIC_STATUSES and (
                native_val is not None or source_usd is not None
            ):
                emit(
                    "VR-13",
                    "warning",
                    f"Non-numeric status {obs_status!r} carries numeric value (possible null-coercion)",
                    obs,
                    expected_value="null value for non-numeric status",
                    actual_value=f"native={native_val}, source_usd={source_usd}",
                )

            # VR-14 (row-level): True zero consistency
            usd_val = _obs_usd_value(obs)
            if obs_status == "observed_true_zero":
                if (usd_val is not None and usd_val != 0) or (
                    native_val is not None and float(native_val) != 0
                ):
                    emit(
                        "VR-14",
                        "warning",
                        "Status observed_true_zero does not match non-zero value",
                        obs,
                        expected_value="0",
                        actual_value=f"usd={usd_val}, native={native_val}",
                    )
            elif obs_status == "observed_positive" and usd_val == 0:
                emit(
                    "VR-14",
                    "warning",
                    "Status observed_positive has zero value; verify true zero vs missing",
                    obs,
                    expected_value="> 0",
                    actual_value="0",
                )

            # VR-20 (boundary map check): structural break entities (e.g., EU_28)
            for role, code_val in (("reporter", rep_code), ("partner", prt_code)):
                if code_val in self._boundary_break_ids:
                    emit(
                        "VR-20",
                        "quarantine",
                        f"Structural boundary entity {code_val!r} detected in {role} (see boundary_map.yaml)",
                        obs,
                        expected_value="current boundary entity (e.g., EU_AGG)",
                        actual_value=code_val,
                    )

        # ---- VR-04: Duplicate natural keys ----
        by_nat_key: dict[tuple[str, ...], list[Mapping[str, Any]]] = defaultdict(list)
        for obs in observations:
            by_nat_key[_natural_key(obs, include_vintage=True)].append(obs)
        for nkey, dupes in by_nat_key.items():
            if len(dupes) > 1:
                for dup in dupes:
                    emit(
                        "VR-04",
                        "error",
                        f"Duplicate natural key detected ({len(dupes)} occurrences)",
                        dup,
                        target_key="|".join(nkey),
                        expected_value="1 row per natural key + vintage",
                        actual_value=f"{len(dupes)} rows",
                    )

        # ---- Group by series for VR-11 (unit changes), VR-14 (drop to 0), VR-15 (extreme MoM/YoY), VR-17 (annual vs months) ----
        by_series: dict[tuple[str, ...], list[Mapping[str, Any]]] = defaultdict(list)
        for obs in observations:
            by_series[_series_key(obs)].append(obs)

        for skey, srows in by_series.items():
            # VR-11 (series-level): unit changes across periods
            units_in_series = {
                str(r.get("quantity_1_unit")).strip().lower()
                for r in srows
                if r.get("quantity_1") is not None and r.get("quantity_1_unit")
            }
            if len(units_in_series) > 1:
                for r in srows:
                    if r.get("quantity_1") is not None:
                        emit(
                            "VR-11",
                            "warning",
                            f"Quantity unit changed across periods in series: {sorted(units_in_series)}",
                            r,
                            expected_value="single consistent unit across series",
                            actual_value=str(sorted(units_in_series)),
                        )

            # Index monthly & annual observed rows by period_key
            monthly_obs: dict[str, Mapping[str, Any]] = {}
            annual_obs: dict[str, Mapping[str, Any]] = {}
            for r in srows:
                freq = str(r.get("frequency") or "")
                pk = str(r.get("period_key") or "")
                if freq == "M":
                    monthly_obs[pk] = r
                elif freq == "A":
                    annual_obs[pk] = r

            # VR-14 (series-level): sudden drop to zero on >= $1M series
            for pk, r in sorted(monthly_obs.items()):
                if str(r.get("quality_status")) != "observed_true_zero":
                    continue
                prev_p = _prev_month(pk)
                prev_r = monthly_obs.get(prev_p) if prev_p else None
                prev_usd = _obs_usd_value(prev_r) if prev_r else None
                if prev_usd is not None and prev_usd >= self.thresholds.extreme_min_value_usd:
                    emit(
                        "VR-14",
                        "warning",
                        f"Sudden drop to true zero from ${prev_usd:,.0f} in {prev_p}",
                        r,
                        expected_value="verify zero vs withheld/missing",
                        actual_value=f"0 (prior={prev_usd:,.0f})",
                    )

            # VR-15: Extreme MoM (>= 50%) and YoY (>= 100%) on max(curr, prior) >= $1M
            for pk, r in sorted(monthly_obs.items()):
                if str(r.get("quality_status")) not in OBSERVED_NUMERIC_STATUSES:
                    continue
                curr_usd = _obs_usd_value(r)
                if curr_usd is None:
                    continue

                # MoM check
                prev_m = _prev_month(pk)
                prev_mr = monthly_obs.get(prev_m) if prev_m else None
                if prev_mr and str(prev_mr.get("quality_status")) in OBSERVED_NUMERIC_STATUSES:
                    prev_usd = _obs_usd_value(prev_mr)
                    if (
                        prev_usd is not None
                        and prev_usd > 0
                        and max(curr_usd, prev_usd) >= self.thresholds.extreme_min_value_usd
                    ):
                        mom_pct = 100.0 * (curr_usd - prev_usd) / prev_usd
                        if abs(mom_pct) >= self.thresholds.extreme_mom_pct:
                            emit(
                                "VR-15",
                                "quarantine",
                                f"Extreme MoM change ({mom_pct:+.1f}%) on {pk} vs {prev_m}",
                                r,
                                expected_value=f"|MoM| < {self.thresholds.extreme_mom_pct:.1f}%",
                                actual_value=f"{mom_pct:+.1f}% (${prev_usd:,.0f} -> ${curr_usd:,.0f})",
                            )

                # YoY check (monthly)
                prev_y = _prev_year_period(pk)
                prev_yr = monthly_obs.get(prev_y) if prev_y else None
                if prev_yr and str(prev_yr.get("quality_status")) in OBSERVED_NUMERIC_STATUSES:
                    prev_usd = _obs_usd_value(prev_yr)
                    if (
                        prev_usd is not None
                        and prev_usd > 0
                        and max(curr_usd, prev_usd) >= self.thresholds.extreme_min_value_usd
                    ):
                        yoy_pct = 100.0 * (curr_usd - prev_usd) / prev_usd
                        if abs(yoy_pct) >= self.thresholds.extreme_yoy_pct:
                            emit(
                                "VR-15",
                                "quarantine",
                                f"Extreme YoY change ({yoy_pct:+.1f}%) on {pk} vs {prev_y}",
                                r,
                                expected_value=f"|YoY| < {self.thresholds.extreme_yoy_pct:.1f}%",
                                actual_value=f"{yoy_pct:+.1f}% (${prev_usd:,.0f} -> ${curr_usd:,.0f})",
                            )

            # VR-17: Annual vs sum of all 12 complete months (>= 5.0% sym_pct_diff)
            for year_pk, ann_r in sorted(annual_obs.items()):
                if str(ann_r.get("quality_status")) not in OBSERVED_NUMERIC_STATUSES:
                    continue
                ann_usd = _obs_usd_value(ann_r)
                if ann_usd is None:
                    continue
                month_keys = [f"{year_pk}-{m:02d}" for m in range(1, 13)]
                month_rows = [monthly_obs.get(mk) for mk in month_keys]
                if not all(
                    mr is not None
                    and str(mr.get("quality_status")) in OBSERVED_NUMERIC_STATUSES
                    and mr.get("is_complete_period") is not False
                    and _obs_usd_value(mr) is not None
                    for mr in month_rows
                ):
                    continue  # Never reconcile partial years.
                sum_months = sum(_obs_usd_value(mr) or 0.0 for mr in month_rows if mr is not None)
                spd = sym_pct_diff(sum_months, ann_usd)
                if spd is not None and abs(spd) >= self.thresholds.annual_vs_months_pct:
                    emit(
                        "VR-17",
                        "quarantine",
                        f"Annual vs 12-month sum discrepancy ({spd:+.1f}%) for {year_pk}",
                        ann_r,
                        target_key=f"{'|'.join(skey)}|{year_pk}",
                        expected_value=f"|sym_pct_diff| < {self.thresholds.annual_vs_months_pct:.1f}%",
                        actual_value=f"{spd:+.1f}% (sum={sum_months:,.0f}, annual={ann_usd:,.0f})",
                    )

        # ---- VR-16, VR-20 (code/name changes), VR-21 (product code changes) vs prior vintage ----
        if prior_observations:
            prior_by_key = {
                _natural_key(p, include_vintage=False): p for p in prior_observations
            }
            prior_geo_names: dict[str, set[str]] = defaultdict(set)
            prior_products: set[str] = set()
            for p in prior_observations:
                prior_geo_names[str(p.get("reporter_code_native") or "")].add(
                    str(p.get("reporter_name_native") or "")
                )
                prior_geo_names[str(p.get("partner_code_native") or "")].add(
                    str(p.get("partner_name_native") or "")
                )
                if p.get("product_code_native"):
                    prior_products.add(str(p["product_code_native"]))

            current_products = {
                str(o["product_code_native"]) for o in observations if o.get("product_code_native")
            }

            for obs in observations:
                nk = _natural_key(obs, include_vintage=False)
                prev = prior_by_key.get(nk)
                if prev is not None:
                    prev_usd = _obs_usd_value(prev)
                    curr_usd = _obs_usd_value(obs)
                    prev_status = str(prev.get("quality_status") or "")
                    curr_status = str(obs.get("quality_status") or "")
                    if prev_usd != curr_usd or prev_status != curr_status:
                        emit(
                            "VR-16",
                            "warning",
                            f"Revision detected vs prior vintage {prev.get('vintage_id')}",
                            obs,
                            expected_value=f"usd={prev_usd}, status={prev_status}",
                            actual_value=f"usd={curr_usd}, status={curr_status}",
                        )

                # VR-20: Country name change for an existing native code
                for code_f, name_f in (
                    ("reporter_code_native", "reporter_name_native"),
                    ("partner_code_native", "partner_name_native"),
                ):
                    code_v = str(obs.get(code_f) or "")
                    name_v = str(obs.get(name_f) or "")
                    if code_v in prior_geo_names and name_v and name_v not in prior_geo_names[code_v]:
                        emit(
                            "VR-20",
                            "quarantine",
                            f"Country name changed for code {code_v!r}: {sorted(prior_geo_names[code_v])} -> {name_v!r}",
                            obs,
                            expected_value=str(sorted(prior_geo_names[code_v])),
                            actual_value=name_v,
                        )

            # VR-21: Added/retired product codes relative to prior vintage
            added_prods = current_products - prior_products
            retired_prods = prior_products - current_products
            for code in sorted(added_prods):
                sample = next(o for o in observations if str(o.get("product_code_native")) == code)
                emit(
                    "VR-21",
                    "quarantine",
                    f"New product code {code!r} appeared relative to prior vintage",
                    sample,
                    expected_value=str(sorted(prior_products)),
                    actual_value=f"added={code}",
                )
            for code in sorted(retired_prods):
                emit(
                    "VR-21",
                    "quarantine",
                    f"Product code {code!r} retired/absent relative to prior vintage",
                    None,
                    target_key=f"product:{code}",
                    expected_value=f"present ({code})",
                    actual_value="absent",
                )

        # ---- VR-18: Strict 8-key mirror discrepancies (>= 10.0%) ----
        mirror_pairs = self._mirror_engine.compare(observations, derived_by_obs_id=derived_by_obs_id)
        result.mirror_comparisons = mirror_pairs
        for pair in mirror_pairs:
            if pair.get("compatibility_status") == "valid_pair" and pair.get("exceeds_trigger"):
                obs_ref = next(
                    (
                        o
                        for o in observations
                        if o.get("observation_id") == pair.get("reporter_obs_id")
                    ),
                    None,
                )
                emit(
                    "VR-18",
                    "warning",
                    f"Mirror discrepancy {pair['sym_pct_diff']:+.1f}% on "
                    f"{pair['reporter_entity_id']}->{pair['partner_entity_id']} "
                    f"({pair['reporter_basis']} vs {pair['partner_basis']}, unadjusted)",
                    obs_ref,
                    target_key=f"{pair['reporter_entity_id']}|{pair['partner_entity_id']}|{pair['product_equivalence_key']}|{pair['period_key']}",
                    expected_value=f"|sym_pct_diff| < {self.thresholds.mirror_discrepancy_pct:.1f}%",
                    actual_value=f"{pair['sym_pct_diff']:+.1f}%",
                )

        # ---- VR-19: Cross-source totals divergence ----
        by_cross_key: dict[tuple[str, ...], list[Mapping[str, Any]]] = defaultdict(list)
        for obs in observations:
            if str(obs.get("quality_status")) not in OBSERVED_NUMERIC_STATUSES:
                continue
            if _obs_usd_value(obs) is None:
                continue
            ckey = (
                str(obs.get("reporter_code_native") or ""),
                str(obs.get("partner_code_native") or ""),
                str(obs.get("flow_code") or ""),
                str(obs.get("period_key") or ""),
                str(obs.get("frequency") or ""),
                str(obs.get("product_code_native") or ""),
            )
            by_cross_key[ckey].append(obs)

        for ckey, rows in by_cross_key.items():
            sources = {str(r.get("source_id") or "") for r in rows}
            if len(sources) < 2:
                continue
            first = rows[0]
            first_usd = _obs_usd_value(first)
            for other in rows[1:]:
                if str(other.get("source_id") or "") == str(first.get("source_id") or ""):
                    continue
                other_usd = _obs_usd_value(other)
                spd = sym_pct_diff(first_usd, other_usd)
                if spd is not None and abs(spd) >= self.thresholds.annual_vs_months_pct:
                    emit(
                        "VR-19",
                        "warning",
                        f"Cross-source divergence ({spd:+.1f}%) between "
                        f"{first.get('source_id')} and {other.get('source_id')}",
                        other,
                        target_key="|".join(ckey),
                        expected_value=f"{first.get('source_id')}: ${first_usd:,.0f}",
                        actual_value=f"{other.get('source_id')}: ${other_usd:,.0f} ({spd:+.1f}%)",
                    )

        result.flagged_by_obs_id = {k: sorted(v) for k, v in flags_map.items()}
        return result
