"""FX conversion, trade_observations_derived builder, and analytical indicators.

Implements docs/methodology/formulas.md (formula_version 0.1.0) with strict guards:
- Source USD precedence, then exact period-matched ECB/BIS FX (never carry forward).
- Missing FX sets status ``incompatible_currency`` and leaves USD null.
- Strict unit-value guards suppress null/non-positive/unknown/differing units.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from memory_intel.core.flash import flash_schedule_code
from memory_intel.core.constants import (
    AGGREGATE_ENTITY_IDS,
    NON_NUMERIC_STATUSES,
    OBSERVED_NUMERIC_STATUSES,
    VALID_QUANTITY_UNITS,
    build_geo_lookup,
    load_concordance,
    load_geography_entities,
    load_product_taxonomy,
)

FORMULA_VERSION = "0.1.0"
FX_SOURCE_PRECEDENCE: tuple[str, ...] = ("ECB", "BIS")


@dataclass(frozen=True)
class FxResolution:
    """Result of resolving canonical USD value for a single observation."""

    canonical_usd_value: float | None
    derived_usd_value: float | None
    usd_value_source: str  # "source_usd" | "derived_fx" | "unavailable"
    fx_rate_used: float | None
    fx_source: str | None
    fx_period: str | None
    missing_fx: bool = False
    invalid_reason: str | None = None


@dataclass(frozen=True)
class UnitValueResult:
    """Result of computing an implied unit value with strict guards."""

    implied_unit_value_usd: float | None
    unit_value_valid: bool
    unit_value_suppress_reason: str | None


def sym_pct_diff(value_a: float | None, value_b: float | None) -> float | None:
    """Compute symmetric percentage difference: 200 * (A - B) / (|A| + |B|).

    Returns None when either input is missing or both are zero.
    """
    if value_a is None or value_b is None:
        return None
    denom = abs(value_a) + abs(value_b)
    if denom == 0:
        return None
    return 200.0 * (value_a - value_b) / denom


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _invalid_amount(value: float | None) -> FxResolution:
    reason = "value_negative" if value is not None and value < 0 else "value_invalid"
    return FxResolution(None, None, "unavailable", None, None, None, invalid_reason=reason)


def _build_fx_index(fx_rates: Sequence[Mapping[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    """Index FX rates by ``(CURRENCY, PERIOD_KEY)``, preferring ECB over BIS (M06).

    Accepts both:
    - Normalized rows carrying ``usd_per_native > 0``.
    - Source-shaped EUR-pivoted rows (e.g., ``ECBFxAdapter``) carrying
      ``base_currency == 'EUR'``, ``quote_unit == 'currency_per_eur'``, and ``rate > 0``.
      Aligned strictly by ``(fx_source, frequency, period_key, rate_basis)``:
      ``usd_per_native = (USD/EUR) / (native/EUR)``.
    """
    precedence = {src: idx for idx, src in enumerate(FX_SOURCE_PRECEDENCE)}
    index: dict[tuple[str, str], dict[str, Any]] = {}

    def _consider(candidate: dict[str, Any]) -> None:
        if not math.isfinite(candidate["usd_per_native"]) or candidate["usd_per_native"] <= 0:
            return
        key = (candidate["currency"], candidate["period_key"])
        existing = index.get(key)
        if existing is None:
            index[key] = candidate
            return
        existing_rank = precedence.get(existing["fx_source"], 99)
        cand_rank = precedence.get(candidate["fx_source"], 99)
        if cand_rank < existing_rank:
            index[key] = candidate
        elif cand_rank == existing_rank:
            if str(candidate.get("publication_date") or "") > str(
                existing.get("publication_date") or ""
            ):
                index[key] = candidate

    eur_pivots: dict[tuple[str, str, str, str], dict[str, dict[str, Any]]] = {}

    for row in fx_rates:
        currency = str(row.get("currency") or "").strip().upper()
        period_key = str(row.get("period_key") or row.get("period") or "").strip()
        src = str(row.get("fx_source") or row.get("source_id") or "").strip().upper()
        direct_rate = row.get("usd_per_native")
        if direct_rate is not None:
            rate_f = _finite_number(direct_rate)
            if not currency or not period_key or rate_f is None or rate_f <= 0:
                continue
            _consider(
                {
                    "currency": currency,
                    "period_key": period_key,
                    "usd_per_native": rate_f,
                    "fx_source": src,
                    "publication_date": row.get("publication_date"),
                    "rate_basis": str(row.get("rate_basis") or "direct_usd_per_native"),
                }
            )
            continue

        base_ccy = str(row.get("base_currency") or "").strip().upper()
        quote_unit = str(row.get("quote_unit") or "").strip().lower()
        raw_rate = row.get("rate")
        if base_ccy == "EUR" and quote_unit == "currency_per_eur" and raw_rate is not None:
            rate_f = _finite_number(raw_rate)
            if not currency or not period_key or rate_f is None or rate_f <= 0:
                continue
            freq = str(row.get("frequency") or row.get("freq") or "M").strip().upper()
            rate_basis = str(row.get("rate_basis") or "period_average").strip().lower()
            bucket = eur_pivots.setdefault((src, freq, period_key, rate_basis), {})
            bucket[currency] = {
                "rate": rate_f,
                "publication_date": row.get("publication_date"),
            }

    for (src, _freq, period_key, rate_basis), quotes in eur_pivots.items():
        usd_entry = quotes.get("USD")
        if usd_entry is None or usd_entry["rate"] <= 0:
            continue
        usd_per_eur = usd_entry["rate"]
        # Record EUR itself as USD/EUR
        _consider(
            {
                "currency": "EUR",
                "period_key": period_key,
                "usd_per_native": usd_per_eur,
                "fx_source": src,
                "publication_date": usd_entry.get("publication_date"),
                "rate_basis": f"{rate_basis}:eur_direct",
            }
        )
        for cur, cur_entry in quotes.items():
            if cur in {"USD", "EUR"}:
                continue
            native_per_eur = cur_entry["rate"]
            if native_per_eur <= 0:
                continue
            _consider(
                {
                    "currency": cur,
                    "period_key": period_key,
                    "usd_per_native": usd_per_eur / native_per_eur,
                    "fx_source": src,
                    "publication_date": cur_entry.get("publication_date") or usd_entry.get("publication_date"),
                    "rate_basis": f"{rate_basis}:ratio_of_eur_quotes",
                }
            )
    return index


def resolve_usd_value(
    obs: Mapping[str, Any],
    fx_index: Mapping[tuple[str, str], Mapping[str, Any]],
) -> FxResolution:
    """Resolve canonical USD value following config/fx/fx_conventions.yaml.

    1. Prefer source-provided ``source_usd_value``.
    2. If ``native_currency == 'USD'`` and ``native_value`` is present, use it directly.
    3. Otherwise look up exact ``(native_currency, period_key)`` match in ``fx_index``.
       NEVER carry forward a prior period's FX rate.
    """
    source_usd = obs.get("source_usd_value")
    if source_usd is not None:
        amount = _finite_number(source_usd)
        if amount is None or amount < 0:
            return _invalid_amount(amount)
        return FxResolution(
            canonical_usd_value=amount,
            derived_usd_value=None,
            usd_value_source="source_usd",
            fx_rate_used=None,
            fx_source=None,
            fx_period=None,
            missing_fx=False,
        )

    native_val = obs.get("native_value")
    native_ccy = str(obs.get("native_currency") or "").strip().upper()
    period_key = str(obs.get("period_key") or "").strip()

    if native_val is None:
        return FxResolution(
            canonical_usd_value=None,
            derived_usd_value=None,
            usd_value_source="unavailable",
            fx_rate_used=None,
            fx_source=None,
            fx_period=None,
            missing_fx=False,
        )

    val = _finite_number(native_val)
    if val is None or val < 0:
        return _invalid_amount(val)
    if native_ccy == "USD":
        return FxResolution(
            canonical_usd_value=val,
            derived_usd_value=None,
            usd_value_source="source_usd",
            fx_rate_used=1.0,
            fx_source=None,
            fx_period=period_key or None,
            missing_fx=False,
        )

    if not native_ccy or native_ccy == "UNKNOWN":
        return FxResolution(
            canonical_usd_value=None,
            derived_usd_value=None,
            usd_value_source="unavailable",
            fx_rate_used=None,
            fx_source=None,
            fx_period=None,
            missing_fx=True,
        )

    fx_entry = fx_index.get((native_ccy, period_key))
    if fx_entry is None:
        return FxResolution(
            canonical_usd_value=None,
            derived_usd_value=None,
            usd_value_source="unavailable",
            fx_rate_used=None,
            fx_source=None,
            fx_period=None,
            missing_fx=True,
        )

    rate = _finite_number(fx_entry.get("usd_per_native"))
    if rate is None or rate <= 0:
        return FxResolution(None, None, "unavailable", None, None, None, missing_fx=True)
    derived = val * rate
    if not math.isfinite(derived):
        return _invalid_amount(None)
    return FxResolution(
        canonical_usd_value=derived,
        derived_usd_value=derived,
        usd_value_source="derived_fx",
        fx_rate_used=rate,
        fx_source=str(fx_entry["fx_source"]),
        fx_period=str(fx_entry["period_key"]),
        missing_fx=False,
    )


def compute_unit_value(
    canonical_usd_value: float | None,
    quantity_1: float | None,
    quantity_1_unit: str | None,
) -> UnitValueResult:
    """Compute implied unit value with strict suppression guards.

    Suppresses whenever:
    - USD value is unavailable (``no_usd``)
    - USD value is non-numeric or non-finite (``value_invalid``)
    - USD value is negative (``value_negative``); true zero ``0.0`` remains valid
    - quantity is missing (``qty_missing``)
    - quantity is non-numeric or non-finite (``qty_invalid``)
    - quantity <= 0 (``qty_non_positive``)
    - unit is missing, unknown, or not in canonical units (``incompatible_unit``)
    """
    if canonical_usd_value is None:
        return UnitValueResult(None, False, "no_usd")
    usd_f = _finite_number(canonical_usd_value)
    if usd_f is None:
        return UnitValueResult(None, False, "value_invalid")
    if usd_f < 0:
        return UnitValueResult(None, False, "value_negative")
    if quantity_1 is None:
        return UnitValueResult(None, False, "qty_missing")
    qty_f = _finite_number(quantity_1)
    if qty_f is None:
        return UnitValueResult(None, False, "qty_invalid")
    if qty_f <= 0:
        return UnitValueResult(None, False, "qty_non_positive")
    unit = str(quantity_1_unit or "").strip().lower()
    if unit not in VALID_QUANTITY_UNITS:
        return UnitValueResult(None, False, "incompatible_unit")
    uv = usd_f / qty_f
    if not math.isfinite(uv):
        return UnitValueResult(None, False, "value_invalid")
    return UnitValueResult(uv, True, None)


def compute_aggregated_unit_value(rows: Sequence[Mapping[str, Any]]) -> UnitValueResult:
    """Compute unit value across aggregated rows, suppressing mixed or invalid units.

    Never converts between ``kg`` and ``pieces``/``units``/``pairs``.
    """
    if not rows:
        return UnitValueResult(None, False, "no_rows")

    units_seen: set[str] = set()
    total_usd = 0.0
    total_qty = 0.0

    for row in rows:
        usd = row.get("canonical_usd_value", row.get("source_usd_value"))
        qty = row.get("quantity_1")
        unit = str(row.get("quantity_1_unit") or "").strip().lower()
        check = compute_unit_value(usd, qty, unit)
        if not check.unit_value_valid:
            return check
        units_seen.add(unit)
        if len(units_seen) > 1:
            return UnitValueResult(None, False, "incompatible_unit")
        total_usd += float(usd)
        total_qty += float(qty)

    return compute_unit_value(total_usd, total_qty, unit)


def _prev_month(period_key: str) -> str | None:
    if len(period_key) != 7 or period_key[4] != "-":
        return None
    year, month = int(period_key[:4]), int(period_key[5:7])
    if month == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month - 1:02d}"


def _prev_year_period(period_key: str) -> str | None:
    if len(period_key) == 7 and period_key[4] == "-":
        return f"{int(period_key[:4]) - 1:04d}-{period_key[5:7]}"
    if len(period_key) == 4 and period_key.isdigit():
        return f"{int(period_key) - 1:04d}"
    return None


def _series_identity(row: Mapping[str, Any]) -> tuple[str, ...]:
    """Full comparable time-series identity key (M05)."""
    return (
        str(row.get("reporter_entity_id") or row.get("reporter_code_native") or ""),
        str(row.get("partner_entity_id") or row.get("partner_code_native") or ""),
        str(row.get("product_code_native") or row.get("harmonised_product_id") or ""),
        str(row.get("classification_revision") or ""),
        str(row.get("flow_code") or ""),
        str(row.get("re_export_indicator") or ""),
        str(row.get("valuation_basis") or row.get("incoterm_basis") or ""),
        str(row.get("frequency") or ""),
        str(row.get("source_id") or ""),
    )


def _index_single_series_periods(
    rows: Sequence[Mapping[str, Any]],
    *,
    allowed_freqs: set[str],
) -> tuple[dict[tuple[tuple[str, ...], str], Mapping[str, Any]], set[tuple[tuple[str, ...], str]]]:
    """Index rows by ``(series_identity, period_key)`` while flagging unresolved duplicates (M05)."""
    by_key: dict[tuple[tuple[str, ...], str], Mapping[str, Any]] = {}
    duplicates: set[tuple[tuple[str, ...], str]] = set()
    for row in rows:
        freq = str(row.get("frequency") or "").strip().upper()
        if freq not in allowed_freqs:
            continue
        period = str(row.get("period_key") or "").strip()
        if not period:
            continue
        key = (_series_identity(row), period)
        if key in by_key:
            duplicates.add(key)
        else:
            by_key[key] = row
    return by_key, duplicates


def _is_eligible_for_metric(row: Mapping[str, Any]) -> bool:
    status = str(row.get("quality_status") or "")
    if status not in OBSERVED_NUMERIC_STATUSES:
        return False
    # M05: require proven completeness (True); unknown (None) or False are suppressed.
    if row.get("is_complete_period") is not True:
        return False
    return row.get("canonical_usd_value") is not None


def compute_net_trade(exports_usd: float | None, imports_usd: float | None) -> float | None:
    """Compute net trade balance: X - M. Returns None if either side is unavailable."""
    if exports_usd is None or imports_usd is None:
        return None
    return float(exports_usd) - float(imports_usd)


def compute_mom(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Compute MoM delta and % within identical comparable series (M05).

    Suppresses across classification breaks, series mismatches, duplicate periods,
    non-adjacent months, unknown/incomplete periods, or zero/missing denominators.
    """
    by_key, duplicates = _index_single_series_periods(rows, allowed_freqs={"M"})
    results: list[dict[str, Any]] = []
    for (sid, period), row in sorted(by_key.items()):
        rev = sid[3]
        prev_p = _prev_month(period)
        prev_key = (sid, prev_p) if prev_p else None
        prev_row = by_key.get(prev_key) if prev_key else None
        reason: str | None = None
        if (sid, period) in duplicates:
            reason = "duplicate_period"
        elif prev_key is not None and prev_key in duplicates:
            reason = "duplicate_previous_period"
        elif not _is_eligible_for_metric(row):
            reason = "incomplete_or_unavailable"
        elif prev_row is None or not _is_eligible_for_metric(prev_row):
            reason = "previous_period_unavailable"

        if reason is not None:
            results.append(
                {
                    "period_key": period,
                    "classification_revision": rev,
                    "mom_delta_usd": None,
                    "mom_pct": None,
                    "suppression_reason": reason,
                }
            )
            continue
        curr_val = float(row["canonical_usd_value"])
        prev_val = float(prev_row["canonical_usd_value"])
        delta = curr_val - prev_val
        pct = None if prev_val == 0 else (100.0 * delta / prev_val)
        results.append(
            {
                "period_key": period,
                "classification_revision": rev,
                "mom_delta_usd": delta,
                "mom_pct": pct,
                "suppression_reason": "zero_denominator" if prev_val == 0 else None,
            }
        )
    return results


def compute_yoy(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Compute YoY delta and % for monthly (t-12) or annual (t-1) comparable series (M05)."""
    by_key, duplicates = _index_single_series_periods(rows, allowed_freqs={"M", "A"})
    results: list[dict[str, Any]] = []
    for (sid, period), row in sorted(by_key.items()):
        rev = sid[3]
        freq = sid[7]
        prev_p = _prev_year_period(period)
        prev_key = (sid, prev_p) if prev_p else None
        prev_row = by_key.get(prev_key) if prev_key else None
        reason: str | None = None
        if (sid, period) in duplicates:
            reason = "duplicate_period"
        elif prev_key is not None and prev_key in duplicates:
            reason = "duplicate_previous_period"
        elif not _is_eligible_for_metric(row):
            reason = "incomplete_or_unavailable"
        elif prev_row is None or not _is_eligible_for_metric(prev_row):
            reason = "previous_period_unavailable"

        if reason is not None:
            results.append(
                {
                    "period_key": period,
                    "frequency": freq,
                    "classification_revision": rev,
                    "yoy_delta_usd": None,
                    "yoy_pct": None,
                    "suppression_reason": reason,
                }
            )
            continue
        curr_val = float(row["canonical_usd_value"])
        prev_val = float(prev_row["canonical_usd_value"])
        delta = curr_val - prev_val
        pct = None if prev_val == 0 else (100.0 * delta / prev_val)
        results.append(
            {
                "period_key": period,
                "frequency": freq,
                "classification_revision": rev,
                "yoy_delta_usd": delta,
                "yoy_pct": pct,
                "suppression_reason": "zero_denominator" if prev_val == 0 else None,
            }
        )
    return results


def compute_ytd(rows: Sequence[Mapping[str, Any]], year: int, up_to_month: int) -> float | None:
    """Compute YTD sum for ``year`` months ``01..up_to_month`` within a single series (M05).

    Returns ``None`` if multiple distinct series are mixed, any month is duplicated,
    or any constituent month is missing, unavailable, or not proven complete.
    """
    if not (1 <= up_to_month <= 12):
        raise ValueError(f"up_to_month must be in 1..12, got {up_to_month}")
    by_key, duplicates = _index_single_series_periods(rows, allowed_freqs={"M"})
    series_ids = {sid for sid, _ in by_key}
    if len(series_ids) != 1:
        return None
    sid = next(iter(series_ids))
    total = 0.0
    for m in range(1, up_to_month + 1):
        pk = f"{year:04d}-{m:02d}"
        if (sid, pk) in duplicates:
            return None
        row = by_key.get((sid, pk))
        if row is None or not _is_eligible_for_metric(row):
            return None
        total += float(row["canonical_usd_value"])
    return total


def compute_rolling(
    rows: Sequence[Mapping[str, Any]],
    window: int = 3,
) -> list[dict[str, Any]]:
    """Compute rolling window sum across consecutive complete months in one series (M05)."""
    if window < 1:
        raise ValueError(f"window must be >= 1, got {window}")
    by_key, duplicates = _index_single_series_periods(rows, allowed_freqs={"M"})
    results: list[dict[str, Any]] = []
    for (sid, pk), _row in sorted(by_key.items()):
        rev = sid[3]
        cursor: str | None = pk
        window_sum = 0.0
        complete = True
        for _ in range(window):
            if cursor is None or (sid, cursor) in duplicates:
                complete = False
                break
            entry = by_key.get((sid, cursor))
            if entry is None or not _is_eligible_for_metric(entry):
                complete = False
                break
            window_sum += float(entry["canonical_usd_value"])
            cursor = _prev_month(cursor)
        results.append(
            {
                "period_key": pk,
                "classification_revision": rev,
                "window": window,
                "rolling_sum_usd": window_sum if complete else None,
            }
        )
    return results


def compute_shares(
    items: Sequence[Mapping[str, Any]],
    *,
    entity_key: str = "entity_id",
    value_key: str = "canonical_usd_value",
) -> dict[str, Any]:
    """Compute mutually exclusive share_pct grouped by entity_id, excluding aggregates (M04)."""
    grouped: dict[str, float] = {}
    excluded_aggregates: list[str] = []
    missing_count = 0

    for item in items:
        eid = str(item.get(entity_key) or "").strip()
        if eid in AGGREGATE_ENTITY_IDS:
            excluded_aggregates.append(eid)
            continue
        status = str(item.get("quality_status") or "observed_positive")
        val = item.get(value_key)
        if status not in OBSERVED_NUMERIC_STATUSES or val is None:
            missing_count += 1
            continue
        grouped[eid] = grouped.get(eid, 0.0) + float(val)

    eligible = sorted(grouped.items(), key=lambda kv: (-kv[1], kv[0]))
    total = sum(v for _, v in eligible)
    shares: list[dict[str, Any]] = []
    for eid, val in eligible:
        pct = None if total == 0 else (100.0 * val / total)
        shares.append({entity_key: eid, value_key: val, "share_pct": pct})

    return {
        "total_usd": total if eligible else None,
        "shares": shares,
        "entity_count": len(eligible),
        "missing_count": missing_count,
        "excluded_aggregates": sorted(set(excluded_aggregates)),
    }


def compute_hhi(
    items: Sequence[Mapping[str, Any]],
    *,
    entity_key: str = "entity_id",
    value_key: str = "canonical_usd_value",
) -> dict[str, Any]:
    """Compute Herfindahl-Hirschman Index (0..10,000) on grouped entity shares (M04)."""
    share_res = compute_shares(items, entity_key=entity_key, value_key=value_key)
    shares = share_res["shares"]
    if not shares or not share_res["total_usd"]:
        return {
            "hhi": None,
            "hhi_rounded": None,
            "entity_count": share_res["entity_count"],
            "excluded_aggregates": share_res["excluded_aggregates"],
        }
    hhi = sum((s["share_pct"] ** 2) for s in shares if s["share_pct"] is not None)
    return {
        "hhi": hhi,
        "hhi_rounded": round(hhi),
        "entity_count": share_res["entity_count"],
        "excluded_aggregates": share_res["excluded_aggregates"],
    }


class DerivedIndicatorBuilder:
    """Builds ``trade_observations_derived`` rows without mutating native observations."""

    def __init__(
        self,
        *,
        entities_cfg: dict[str, Any] | None = None,
        taxonomy_cfg: dict[str, Any] | None = None,
        concordance_rows: list[dict[str, str]] | None = None,
    ) -> None:
        self._entities_cfg = entities_cfg if entities_cfg is not None else load_geography_entities()
        self._taxonomy_cfg = taxonomy_cfg if taxonomy_cfg is not None else load_product_taxonomy()
        self._concordance_rows = (
            concordance_rows if concordance_rows is not None else load_concordance()
        )
        self._geo_lookup = build_geo_lookup(self._entities_cfg)
        self._geo_map_version = str(self._entities_cfg.get("geo_map_version") or "1.0.0")
        self._taxonomy_version = str(self._taxonomy_cfg.get("taxonomy_version") or "1.0.0")
        self._product_lookup: dict[str, dict[str, str]] = {}
        self._product_lookup_normalized: dict[str, dict[str, str]] = {}
        for row in self._concordance_rows:
            code = str(row.get("original_code") or "").strip()
            if code and code != "UNRESOLVED":
                self._product_lookup[code] = row
                norm_code = code.replace(".", "").replace(" ", "")
                if norm_code and norm_code not in self._product_lookup_normalized:
                    self._product_lookup_normalized[norm_code] = row

    def map_entity(self, code_native: str | None, name_native: str | None) -> str:
        """Resolve native reporter/partner code or name to canonical entity_id."""
        for candidate in (code_native, name_native):
            if candidate is None:
                continue
            cleaned = str(candidate).strip()
            if not cleaned:
                continue
            if cleaned in self._geo_lookup:
                return self._geo_lookup[cleaned]
            if cleaned.upper() in self._geo_lookup:
                return self._geo_lookup[cleaned.upper()]
        return "UNMAPPED"

    def map_product(
        self, product_code_native: str | None, *, source: str | None = None,
        flow: str | None = None, period: str | None = None,
    ) -> tuple[str, str, str]:
        """Resolve product code to (harmonised_product_id, concordance_version, confidence)."""
        code = str(product_code_native or "").strip()
        entry = self._product_lookup.get(code)
        if entry is None and code:
            norm_code = code.replace(".", "").replace(" ", "")
            entry = self._product_lookup_normalized.get(norm_code)
        if entry is None or entry.get("harmonised_code") == "memory_ic_flash":
            verified = flash_schedule_code(code, source, flow, period)
            entry = self._product_lookup.get(verified) if verified else None
        if entry is None:
            return ("unmapped", self._taxonomy_version, "unresolved")
        return (
            str(entry.get("harmonised_code") or "unmapped"),
            str(entry.get("concordance_version") or self._taxonomy_version),
            str(entry.get("mapping_confidence") or "unresolved"),
        )

    def build_derived_rows(
        self,
        observations: Sequence[Mapping[str, Any]],
        fx_rates: Sequence[Mapping[str, Any]] = (),
    ) -> list[dict[str, Any]]:
        """Transform normalized observations + FX table into ``trade_observations_derived`` rows."""
        fx_index = _build_fx_index(fx_rates)
        derived_rows: list[dict[str, Any]] = []

        for obs in observations:
            fx_res = resolve_usd_value(obs, fx_index)
            original_status = str(obs.get("quality_status") or "missing")

            # Missing FX strictly sets status to incompatible_currency without guessing.
            effective_status = original_status
            if fx_res.missing_fx and original_status in OBSERVED_NUMERIC_STATUSES:
                effective_status = "incompatible_currency"

            if fx_res.invalid_reason and original_status in OBSERVED_NUMERIC_STATUSES:
                effective_status = "missing"

            raw_qty = obs.get("quantity_1")
            raw_unit = obs.get("quantity_1_unit")
            derived_qty = raw_qty
            derived_unit = raw_unit
            converted_from_100kg = False
            if raw_qty is not None and not isinstance(raw_qty, bool) and str(raw_unit or "").strip().lower() == "100kg":
                try:
                    raw_qty_f = float(raw_qty)
                except (TypeError, ValueError, OverflowError):
                    derived_qty = None
                else:
                    derived_qty = raw_qty_f * 100.0
                    derived_unit = "kg"
                    converted_from_100kg = math.isfinite(derived_qty)

            uv_res = compute_unit_value(
                fx_res.canonical_usd_value,
                derived_qty,
                derived_unit,
            )

            if fx_res.invalid_reason:
                uv_res = UnitValueResult(None, False, fx_res.invalid_reason)

            harmonised_id, conc_ver, mapping_conf = self.map_product(
                obs.get("product_code_native"), source=obs.get("source_id"),
                flow=obs.get("flow_code"), period=obs.get("period_key"),
            )
            reporter_eid = self.map_entity(
                obs.get("reporter_code_native"), obs.get("reporter_name_native")
            )
            partner_eid = self.map_entity(
                obs.get("partner_code_native"), obs.get("partner_name_native")
            )

            if effective_status in NON_NUMERIC_STATUSES or effective_status == "incompatible_currency":
                calc_conf = "suppressed"
            elif fx_res.missing_fx or mapping_conf == "unresolved":
                calc_conf = "low"
            elif fx_res.usd_value_source == "derived_fx" or mapping_conf == "broad_proxy":
                calc_conf = "medium"
            else:
                calc_conf = "high"

            notes = obs.get("notes_caveats")
            if fx_res.missing_fx and original_status in OBSERVED_NUMERIC_STATUSES:
                note_extra = "FX rate missing for exact period; marked incompatible_currency (no carry-forward)."
                notes = f"{notes} | {note_extra}" if notes else note_extra
            if fx_res.invalid_reason:
                note_extra = f"Trade amount suppressed ({fx_res.invalid_reason})."
                notes = f"{notes} | {note_extra}" if notes else note_extra
            if converted_from_100kg:
                note_extra = "Quantity converted from native 100kg to kg (x100) in derived layer."
                notes = f"{notes} | {note_extra}" if notes else note_extra

            derived_rows.append(
                {
                    "observation_id": obs.get("observation_id"),
                    "source_id": obs.get("source_id"),
                    "period_key": obs.get("period_key"),
                    "frequency": obs.get("frequency"),
                    "flow_code": obs.get("flow_code"),
                    "classification_revision": obs.get("classification_revision"),
                    "product_code_native": obs.get("product_code_native"),
                    "canonical_usd_value": fx_res.canonical_usd_value,
                    "usd_value_source": fx_res.usd_value_source,
                    "derived_usd_value": fx_res.derived_usd_value,
                    "fx_rate_used": fx_res.fx_rate_used,
                    "fx_source": fx_res.fx_source,
                    "fx_period": fx_res.fx_period,
                    "implied_unit_value_usd": uv_res.implied_unit_value_usd,
                    "unit_value_valid": uv_res.unit_value_valid,
                    "unit_value_suppress_reason": uv_res.unit_value_suppress_reason,
                    "quantity_1_unit": derived_unit,
                    "harmonised_product_id": harmonised_id,
                    "concordance_version": conc_ver,
                    "mapping_confidence": mapping_conf,
                    "reporter_entity_id": reporter_eid,
                    "partner_entity_id": partner_eid,
                    "geo_map_version": self._geo_map_version,
                    "formula_version": FORMULA_VERSION,
                    "quality_status": effective_status,
                    "calculation_confidence": calc_conf,
                    "notes_caveats": notes,
                }
            )
        return derived_rows
