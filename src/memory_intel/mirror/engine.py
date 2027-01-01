"""Strict 8-key mirror comparison engine (docs/methodology/formulas.md §2.8, VR-18).

All 8 compatibility keys must match for a valid mirror pair:
1. period_key
2. frequency
3. product_equivalence_key
4. classification_revision
5. direction_reversed (A.reporter == B.partner and A.partner == B.reporter)
6. flow_compatible (export <-> import, or re_export <-> re_import)
7. quantity_basis_compatible (quantity presence/basis aligned)
8. unit_compatible (canonical quantity units match; never mix kg vs pieces)

FOB and CIF bases are kept strictly separate. Optional freight/insurance notes
are informational ONLY — NO silent reconciliation or adjustment is ever performed.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from memory_intel.core.constants import (
    OBSERVED_NUMERIC_STATUSES,
    VALID_QUANTITY_UNITS,
    build_geo_lookup,
    load_app_config,
)
from memory_intel.derived.indicators import sym_pct_diff

DEFAULT_MIRROR_DISCREPANCY_PCT = 10.0

MIRROR_JOIN_KEYS: tuple[str, ...] = (
    "period_key",
    "frequency",
    "product_equivalence_key",
    "classification_revision",
    "direction_reversed",
    "flow_compatible",
    "quantity_basis_compatible",
    "unit_compatible",
)

_EXPORT_FLOWS = frozenset({"export", "re_export"})
_IMPORT_FLOWS = frozenset({"import", "re_import"})


def _load_mirror_threshold() -> float:
    try:
        cfg = load_app_config()
        return float(
            cfg.get("validation_thresholds", {}).get(
                "mirror_discrepancy_pct", DEFAULT_MIRROR_DISCREPANCY_PCT
            )
        )
    except Exception:
        return DEFAULT_MIRROR_DISCREPANCY_PCT


def _extract_usd_value(obs: Mapping[str, Any]) -> float | None:
    for key in ("canonical_usd_value", "source_usd_value", "derived_usd_value"):
        val = obs.get(key)
        if val is not None:
            return float(val)
    if str(obs.get("native_currency") or "").upper() == "USD" and obs.get("native_value") is not None:
        return float(obs["native_value"])
    return None


def _resolve_entity(
    obs: Mapping[str, Any],
    *,
    role: str,
    geo_lookup: Mapping[str, str],
) -> str:
    eid = obs.get(f"{role}_entity_id")
    if eid and str(eid).strip() and str(eid).strip() != "UNMAPPED":
        return str(eid).strip()
    for field_name in (f"{role}_code_native", f"{role}_name_native"):
        val = obs.get(field_name)
        if val is None:
            continue
        cleaned = str(val).strip()
        if cleaned in geo_lookup:
            return geo_lookup[cleaned]
        if cleaned.upper() in geo_lookup:
            return geo_lookup[cleaned.upper()]
    return str(obs.get(f"{role}_code_native") or "").strip()


def _product_equivalence_key(obs: Mapping[str, Any]) -> str:
    rev = str(obs.get("classification_revision") or "unknown").strip()
    code = str(obs.get("product_code_native") or "").strip()
    return f"{rev}:{code}"


def _flow_pair_compatible(exp_flow: str, imp_flow: str) -> bool:
    if exp_flow == "export" and imp_flow == "import":
        return True
    return exp_flow == "re_export" and imp_flow == "re_import"


def _quantity_basis_and_unit_check(
    exp_obs: Mapping[str, Any],
    imp_obs: Mapping[str, Any],
) -> tuple[bool, bool, str | None]:
    exp_has_qty = exp_obs.get("quantity_1") is not None
    imp_has_qty = imp_obs.get("quantity_1") is not None
    if exp_has_qty != imp_has_qty:
        return False, False, "Quantity reported on only one side of the mirror pair"

    if not exp_has_qty and not imp_has_qty:
        return True, True, None

    exp_unit = str(exp_obs.get("quantity_1_unit") or "").strip().lower()
    imp_unit = str(imp_obs.get("quantity_1_unit") or "").strip().lower()
    # Compatible mass bases. The derived layer alone converts numeric quantities.
    exp_unit = "kg" if exp_unit == "100kg" else exp_unit
    imp_unit = "kg" if imp_unit == "100kg" else imp_unit
    if exp_unit not in VALID_QUANTITY_UNITS or imp_unit not in VALID_QUANTITY_UNITS:
        return True, False, f"Unknown/non-canonical quantity unit ({exp_unit!r} vs {imp_unit!r})"
    if exp_unit != imp_unit:
        return True, False, f"Unit mismatch ({exp_unit} vs {imp_unit}); never convert kg <-> pieces"
    return True, True, None


def _freight_insurance_note(reporter_basis: str, partner_basis: str) -> str | None:
    if reporter_basis == "FOB" and partner_basis == "CIF":
        return (
            "Informational only (NOT applied): exporter reports FOB while importer reports CIF. "
            "Freight and insurance costs typically explain part of importer > exporter gaps "
            "(no silent reconciliation performed)."
        )
    if reporter_basis == "CIF" and partner_basis == "FOB":
        return (
            "Informational only (NOT applied): exporter reports CIF while importer reports FOB "
            "(inverted basis; no silent reconciliation performed)."
        )
    return None


@dataclass(frozen=True)
class MirrorEngineConfig:
    """Configuration for the strict 8-key mirror comparison engine."""

    discrepancy_threshold_pct: float = DEFAULT_MIRROR_DISCREPANCY_PCT
    keep_fob_cif_separate: bool = True


class MirrorComparisonEngine:
    """Compares mirrored bilateral trade flows using all 8 strict compatibility keys."""

    def __init__(
        self,
        config: MirrorEngineConfig | None = None,
        *,
        geo_lookup: Mapping[str, str] | None = None,
    ) -> None:
        self.config = config or MirrorEngineConfig(
            discrepancy_threshold_pct=_load_mirror_threshold(),
            keep_fob_cif_separate=True,
        )
        self._geo_lookup = dict(geo_lookup) if geo_lookup is not None else build_geo_lookup()

    def compare(
        self,
        observations: Sequence[Mapping[str, Any]],
        *,
        derived_by_obs_id: Mapping[str, Mapping[str, Any]] | None = None,
        historical_pairs: Sequence[Mapping[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """Run strict 8-key mirror matching across ``observations``.

        Returns a list of ``mirror_comparisons`` dicts including valid pairs,
        incompatible pairs (with explicit reason), and unmatched single-sided flows.
        """
        if derived_by_obs_id:
            observations = [
                {**obs, "canonical_usd_value": derived_by_obs_id.get(
                    str(obs.get("observation_id")), {}).get("canonical_usd_value", obs.get("canonical_usd_value"))}
                for obs in observations
            ]
        # Build trailing historical median sym_pct_diff per (exporter, importer, product_key).
        hist_index: dict[tuple[str, str, str], list[float]] = defaultdict(list)
        if historical_pairs:
            for hp in historical_pairs:
                if hp.get("compatibility_status") == "valid_pair" and hp.get("sym_pct_diff") is not None:
                    hkey = (
                        str(hp.get("reporter_entity_id") or ""),
                        str(hp.get("partner_entity_id") or ""),
                        str(hp.get("product_equivalence_key") or ""),
                    )
                    hist_index[hkey].append(float(hp["sym_pct_diff"]))

        # Index export-side and import-side observations by corridor + period + frequency.
        exports: list[tuple[str, str, Mapping[str, Any]]] = []
        imports_by_key: dict[tuple[str, str, str, str], list[Mapping[str, Any]]] = defaultdict(list)

        for obs in observations:
            status = str(obs.get("quality_status") or "")
            if status not in OBSERVED_NUMERIC_STATUSES:
                continue
            flow = str(obs.get("flow_code") or "").strip()
            rep = _resolve_entity(obs, role="reporter", geo_lookup=self._geo_lookup)
            prt = _resolve_entity(obs, role="partner", geo_lookup=self._geo_lookup)
            pk = str(obs.get("period_key") or "").strip()
            freq = str(obs.get("frequency") or "").strip()

            if flow in _EXPORT_FLOWS:
                exports.append((rep, prt, obs))
            elif flow in _IMPORT_FLOWS:
                # Reversed corridor key: importer == export's partner, origin == export's reporter.
                imports_by_key[(prt, rep, pk, freq)].append(obs)

        matched_imp_ids: set[str] = set()
        results: list[dict[str, Any]] = []

        for exp_rep, exp_prt, exp_obs in exports:
            pk = str(exp_obs.get("period_key") or "").strip()
            freq = str(exp_obs.get("frequency") or "").strip()
            exp_rev = str(exp_obs.get("classification_revision") or "unknown").strip()
            exp_prod_key = _product_equivalence_key(exp_obs)
            exp_flow = str(exp_obs.get("flow_code") or "").strip()
            exp_basis = str(exp_obs.get("incoterm_basis") or "unknown").strip()
            exp_val = _extract_usd_value(exp_obs)

            candidates = imports_by_key.get((exp_rep, exp_prt, pk, freq), [])
            if not candidates:
                results.append(
                    {
                        "period_key": pk,
                        "frequency": freq,
                        "product_equivalence_key": exp_prod_key,
                        "classification_revision": exp_rev,
                        "direction_reversed": False,
                        "flow_compatible": False,
                        "quantity_basis_compatible": False,
                        "unit_compatible": False,
                        "reporter_entity_id": exp_rep,
                        "partner_entity_id": exp_prt,
                        "reporter_obs_id": exp_obs.get("observation_id"),
                        "partner_obs_id": None,
                        "reporter_value_usd": exp_val,
                        "partner_value_usd": None,
                        "reporter_basis": exp_basis,
                        "partner_basis": "unknown",
                        "abs_diff_usd": None,
                        "sym_pct_diff": None,
                        "historical_deviation": None,
                        "exceeds_trigger": False,
                        "compatibility_status": "unmatched",
                        "freight_insurance_note": None,
                        "caveats": "No mirror import observation found for reversed corridor/period/frequency.",
                    }
                )
                continue

            for imp_obs in candidates:
                imp_obs_id = imp_obs.get("observation_id")
                if imp_obs_id:
                    matched_imp_ids.add(str(imp_obs_id))

                imp_rev = str(imp_obs.get("classification_revision") or "unknown").strip()
                imp_prod_key = _product_equivalence_key(imp_obs)
                imp_flow = str(imp_obs.get("flow_code") or "").strip()
                imp_basis = str(imp_obs.get("incoterm_basis") or "unknown").strip()
                imp_val = _extract_usd_value(imp_obs)

                direction_reversed = True
                flow_ok = _flow_pair_compatible(exp_flow, imp_flow)
                rev_ok = exp_rev == imp_rev
                prod_ok = exp_prod_key == imp_prod_key
                qty_basis_ok, unit_ok, qty_note = _quantity_basis_and_unit_check(exp_obs, imp_obs)

                caveat_parts: list[str] = []
                if not rev_ok:
                    compat_status = "incompatible_classification"
                    caveat_parts.append(f"Classification revision mismatch: {exp_rev} vs {imp_rev}.")
                elif not prod_ok:
                    compat_status = "incompatible_product"
                    caveat_parts.append(f"Product mismatch: {exp_prod_key} vs {imp_prod_key}.")
                elif not flow_ok:
                    compat_status = "incompatible_flow"
                    caveat_parts.append(f"Flow mismatch: {exp_flow} vs {imp_flow}.")
                elif not qty_basis_ok:
                    compat_status = "incompatible_quantity_basis"
                    if qty_note:
                        caveat_parts.append(qty_note)
                elif not unit_ok:
                    compat_status = "incompatible_unit"
                    if qty_note:
                        caveat_parts.append(qty_note)
                else:
                    compat_status = "valid_pair"

                freight_note = _freight_insurance_note(exp_basis, imp_basis)
                if exp_basis != imp_basis:
                    caveat_parts.append(f"Unadjusted {exp_basis} vs {imp_basis}")

                abs_diff: float | None = None
                spd: float | None = None
                hist_dev: float | None = None
                exceeds = False

                if compat_status == "valid_pair" and exp_val is not None and imp_val is not None:
                    abs_diff = exp_val - imp_val
                    spd = sym_pct_diff(exp_val, imp_val)
                    if spd is not None:
                        exceeds = abs(spd) >= self.config.discrepancy_threshold_pct
                        hist_vals = hist_index.get((exp_rep, exp_prt, exp_prod_key), [])
                        if hist_vals:
                            hist_dev = spd - statistics.median(hist_vals)

                results.append(
                    {
                        "period_key": pk,
                        "frequency": freq,
                        "product_equivalence_key": exp_prod_key,
                        "classification_revision": exp_rev,
                        "direction_reversed": direction_reversed,
                        "flow_compatible": flow_ok,
                        "quantity_basis_compatible": qty_basis_ok,
                        "unit_compatible": unit_ok,
                        "reporter_entity_id": exp_rep,
                        "partner_entity_id": exp_prt,
                        "reporter_obs_id": exp_obs.get("observation_id"),
                        "partner_obs_id": imp_obs_id,
                        "reporter_value_usd": exp_val,
                        "partner_value_usd": imp_val,
                        "reporter_basis": exp_basis,
                        "partner_basis": imp_basis,
                        "abs_diff_usd": abs_diff,
                        "sym_pct_diff": spd,
                        "historical_deviation": hist_dev,
                        "exceeds_trigger": exceeds,
                        "compatibility_status": compat_status,
                        "freight_insurance_note": freight_note,
                        "caveats": "; ".join(caveat_parts) if caveat_parts else None,
                    }
                )

        # Surface unmatched import-side rows explicitly (never hide).
        for (exp_rep, exp_prt, pk, freq), imp_list in imports_by_key.items():
            for imp_obs in imp_list:
                imp_id = imp_obs.get("observation_id")
                if imp_id and str(imp_id) in matched_imp_ids:
                    continue
                results.append(
                    {
                        "period_key": pk,
                        "frequency": freq,
                        "product_equivalence_key": _product_equivalence_key(imp_obs),
                        "classification_revision": str(
                            imp_obs.get("classification_revision") or "unknown"
                        ).strip(),
                        "direction_reversed": False,
                        "flow_compatible": False,
                        "quantity_basis_compatible": False,
                        "unit_compatible": False,
                        "reporter_entity_id": exp_rep,
                        "partner_entity_id": exp_prt,
                        "reporter_obs_id": None,
                        "partner_obs_id": imp_id,
                        "reporter_value_usd": None,
                        "partner_value_usd": _extract_usd_value(imp_obs),
                        "reporter_basis": "unknown",
                        "partner_basis": str(imp_obs.get("incoterm_basis") or "unknown").strip(),
                        "abs_diff_usd": None,
                        "sym_pct_diff": None,
                        "historical_deviation": None,
                        "exceeds_trigger": False,
                        "compatibility_status": "unmatched",
                        "freight_insurance_note": None,
                        "caveats": "No mirror export observation found for reversed corridor/period/frequency.",
                    }
                )

        return results
