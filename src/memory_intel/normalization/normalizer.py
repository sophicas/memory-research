"""Source-native observation normalizer preserving all 36 contractual fields and 17 statuses."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from memory_intel.core.constants import (
    CONTRACTUAL_OBSERVATION_FIELDS,
    OBSERVATION_STATUS_SET,
    SYNTHETIC_MARKER,
    VALID_FLOW_CODES,
    VALID_INCOTERM_BASES,
    VALID_QUANTITY_UNITS_WITH_UNKNOWN,
)
from memory_intel.schema_utils import build_validator

# Exact flow aliases seen in customs/trade APIs (zero guessing for unknown strings).
_FLOW_ALIASES: dict[str, str] = {
    "x": "export",
    "exp": "export",
    "export": "export",
    "exports": "export",
    "m": "import",
    "imp": "import",
    "import": "import",
    "imports": "import",
    "rx": "re_export",
    "re-export": "re_export",
    "re_export": "re_export",
    "reexport": "re_export",
    "rm": "re_import",
    "re-import": "re_import",
    "re_import": "re_import",
    "reimport": "re_import",
    "unspecified": "unspecified",
}

_UNIT_ALIASES: dict[str, str] = {
    "kg": "kg",
    "kgs": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "u": "units",
    "unit": "units",
    "units": "units",
    "no": "units",
    "pcs": "pieces",
    "piece": "pieces",
    "pieces": "pieces",
    "pairs": "pairs",
    "pair": "pairs",
    "unknown": "unknown",
}

_STATUS_ALIASES: dict[str, str] = {status: status for status in OBSERVATION_STATUS_SET}


def _utc_now_rfc3339() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean_code(value: Any) -> str:
    """Convert code to string while preserving leading zeros."""
    if value is None:
        return ""
    return str(value).strip()


def _clean_optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text != "" else None


def _parse_optional_number(value: Any) -> float | None:
    """Parse numeric value strictly; NEVER coerce None/blank/sentinel strings to 0."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text == "" or text.lower() in {"na", "n/a", "null", "none", "-", "..", "...", "c", "s"}:
        return None
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def compute_record_hash(record: Mapping[str, Any]) -> str:
    """Compute a deterministic SHA-256 hash over the canonical contractual fields."""
    payload = {field_name: record.get(field_name) for field_name in CONTRACTUAL_OBSERVATION_FIELDS}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_observation_id(record: Mapping[str, Any]) -> str:
    """Compute a deterministic observation ID from natural key fields + vintage_id."""
    key_parts = [
        str(record.get("source_id") or ""),
        str(record.get("vintage_id") or ""),
        str(record.get("reporter_code_native") or ""),
        str(record.get("partner_code_native") or ""),
        str(record.get("flow_code") or ""),
        str(record.get("period_key") or ""),
        str(record.get("frequency") or ""),
        str(record.get("product_code_native") or ""),
        str(record.get("customs_regime") or ""),
        str(record.get("re_export_indicator") or ""),
        str(record.get("incoterm_basis") or ""),
    ]
    digest = hashlib.sha256("|".join(key_parts).encode("utf-8")).hexdigest()[:16]
    return f"obs_{digest}"


def _tag_synthetic_note(notes_caveats: str | None, *, is_synthetic: bool, data_label: str | None) -> str | None:
    if not is_synthetic and (data_label or "").upper() != SYNTHETIC_MARKER:
        return notes_caveats
    tag = f"[{SYNTHETIC_MARKER}]"
    if notes_caveats is None:
        return f"{tag} Synthetic test fixture — not real trade evidence."
    if SYNTHETIC_MARKER in notes_caveats.upper():
        return notes_caveats
    return f"{tag} {notes_caveats}"


def _infer_quality_status(
    explicit_status: Any,
    *,
    source_usd_value: float | None,
    native_value: float | None,
) -> str:
    """Resolve canonical 17-state observation_status without lossy coercion."""
    if explicit_status is not None:
        candidate = str(explicit_status).strip()
        if candidate in _STATUS_ALIASES:
            return _STATUS_ALIASES[candidate]
        # Preserve unknown strings untouched so schema/VR validation catches them loudly.
        return candidate

    best_value = source_usd_value if source_usd_value is not None else native_value
    if best_value is None:
        return "missing"
    if best_value == 0:
        return "observed_true_zero"
    if best_value > 0:
        return "observed_positive"
    return "pending_review"


@dataclass(frozen=True)
class SchemaValidationError:
    """Structured error from Draft 2020-12 JSON Schema validation."""

    index: int
    observation_id: str | None
    path: str
    message: str


@dataclass
class NormalizedBatch:
    """Result of normalizing and schema-validating a batch of source-native records."""

    observations: list[dict[str, Any]] = field(default_factory=list)
    invalid_records: list[dict[str, Any]] = field(default_factory=list)
    schema_errors: list[SchemaValidationError] = field(default_factory=list)
    is_synthetic: bool = False
    data_label: str | None = None


class ObservationNormalizer:
    """Normalizes source-native trade dicts into canonical 36-field observation records.

    Never drops rows silently and never coerces missing/confidential/blocked values to 0.
    """

    def __init__(self) -> None:
        self._validator = build_validator("observation.schema.json")

    def normalize_record(
        self,
        raw: Mapping[str, Any],
        *,
        source_id: str | None = None,
        dataset_id: str | None = None,
        vintage_id: str | None = None,
        raw_artifact_id: str | None = None,
        source_publisher: str | None = None,
        dataset_name: str | None = None,
        source_url: str | None = None,
        licence_status: str | None = None,
        retrieval_ts_utc: str | None = None,
        is_synthetic: bool = False,
        data_label: str | None = None,
    ) -> dict[str, Any]:
        """Normalize a single source-native mapping preserving all 36+ fields."""
        record_is_synthetic = bool(
            is_synthetic
            or raw.get("is_synthetic") is True
            or str(raw.get("data_label") or "").upper() == SYNTHETIC_MARKER
        )
        effective_label = data_label or (
            SYNTHETIC_MARKER if record_is_synthetic else _clean_optional_str(raw.get("data_label"))
        )

        # Flow code normalization (preserve unknown verbatim for validation to reject).
        raw_flow = _clean_optional_str(raw.get("flow_code"))
        if raw_flow is not None:
            mapped_flow = _FLOW_ALIASES.get(raw_flow.lower(), raw_flow)
            flow_code = mapped_flow if mapped_flow in VALID_FLOW_CODES else raw_flow
        else:
            flow_code = ""

        # Currency normalization (uppercase ISO 4217; preserve 'unknown').
        raw_currency = _clean_optional_str(raw.get("native_currency"))
        if raw_currency is None:
            native_currency: str | None = None
        elif raw_currency.lower() == "unknown":
            native_currency = "unknown"
        else:
            native_currency = raw_currency.upper()

        # Quantity unit normalization (never convert kg <-> pieces).
        raw_unit = _clean_optional_str(raw.get("quantity_1_unit"))
        if raw_unit is None:
            quantity_1_unit: str | None = None
        else:
            lowered = raw_unit.lower()
            mapped_unit = _UNIT_ALIASES.get(lowered, raw_unit)
            quantity_1_unit = (
                mapped_unit if mapped_unit in VALID_QUANTITY_UNITS_WITH_UNKNOWN else raw_unit
            )

        # Incoterm casing canonicalization.
        raw_incoterm = _clean_optional_str(raw.get("incoterm_basis"))
        if raw_incoterm is None:
            incoterm_basis = "unknown"
        elif raw_incoterm.upper() in VALID_INCOTERM_BASES:
            incoterm_basis = raw_incoterm.upper()
        elif raw_incoterm.lower() in {"mixed", "unknown"}:
            incoterm_basis = raw_incoterm.lower()
        else:
            incoterm_basis = raw_incoterm

        native_value = _parse_optional_number(raw.get("native_value"))
        source_usd_value = _parse_optional_number(raw.get("source_usd_value"))
        derived_usd_value = _parse_optional_number(raw.get("derived_usd_value"))
        fx_rate_used = _parse_optional_number(raw.get("fx_rate_used"))
        quantity_1 = _parse_optional_number(raw.get("quantity_1"))
        quantity_2 = _parse_optional_number(raw.get("quantity_2"))

        quality_status = _infer_quality_status(
            raw.get("quality_status", raw.get("observation_status")),
            source_usd_value=source_usd_value,
            native_value=native_value,
        )

        # Preserve validation flags deduplicated in order.
        raw_flags = raw.get("validation_flags")
        if isinstance(raw_flags, list):
            seen: set[str] = set()
            validation_flags: list[str] = []
            for flag in raw_flags:
                flag_str = str(flag).strip()
                if flag_str and flag_str not in seen:
                    seen.add(flag_str)
                    validation_flags.append(flag_str)
        else:
            validation_flags = []

        notes_caveats = _tag_synthetic_note(
            _clean_optional_str(raw.get("notes_caveats")),
            is_synthetic=record_is_synthetic,
            data_label=effective_label,
        )

        normalized: dict[str, Any] = {
            # Technical envelope fields
            "source_id": _clean_optional_str(source_id or raw.get("source_id")),
            "dataset_id": _clean_optional_str(dataset_id or raw.get("dataset_id")),
            "quantity_2_unit": _clean_optional_str(raw.get("quantity_2_unit")),
            "is_complete_period": raw.get("is_complete_period")
            if isinstance(raw.get("is_complete_period"), bool) or raw.get("is_complete_period") is None
            else bool(raw.get("is_complete_period")),
            "raw_artifact_id": _clean_optional_str(raw_artifact_id or raw.get("raw_artifact_id")),
            # All 36 contractual fields (schemas/observation.schema.json)
            "reporter_name_native": str(raw.get("reporter_name_native") or "").strip(),
            "reporter_code_native": _clean_code(raw.get("reporter_code_native")),
            "partner_name_native": str(raw.get("partner_name_native") or "").strip(),
            "partner_code_native": _clean_code(raw.get("partner_code_native")),
            "flow_code": flow_code,
            "period_key": str(raw.get("period_key") or "").strip(),
            "frequency": str(raw.get("frequency") or "").strip().upper(),
            "product_code_native": _clean_code(raw.get("product_code_native")),
            "product_desc_native": _clean_optional_str(raw.get("product_desc_native")),
            "classification_system": str(raw.get("classification_system") or "").strip(),
            "classification_revision": str(raw.get("classification_revision") or "").strip(),
            "customs_regime": _clean_optional_str(raw.get("customs_regime")),
            "native_value": native_value,
            "native_currency": native_currency,
            "source_usd_value": source_usd_value,
            "derived_usd_value": derived_usd_value,
            "fx_rate_used": fx_rate_used,
            "fx_source": _clean_optional_str(raw.get("fx_source")),
            "fx_period": _clean_optional_str(raw.get("fx_period")),
            "quantity_1": quantity_1,
            "quantity_1_unit": quantity_1_unit,
            "quantity_2": quantity_2,
            "valuation_basis": str(raw.get("valuation_basis") or "unknown").strip(),
            "incoterm_basis": incoterm_basis,
            "re_export_indicator": str(raw.get("re_export_indicator") or "unspecified").strip(),
            "source_publisher": str(source_publisher or raw.get("source_publisher") or "").strip(),
            "dataset_name": str(dataset_name or raw.get("dataset_name") or "").strip(),
            "source_url": str(source_url or raw.get("source_url") or "").strip(),
            "retrieval_ts_utc": str(
                retrieval_ts_utc or raw.get("retrieval_ts_utc") or _utc_now_rfc3339()
            ).strip(),
            "publication_date": _clean_optional_str(raw.get("publication_date")),
            "vintage_id": str(vintage_id or raw.get("vintage_id") or "").strip(),
            "revision_status": str(raw.get("revision_status") or "unknown").strip(),
            "licence_status": str(licence_status or raw.get("licence_status") or "unresolved").strip(),
            "quality_status": quality_status,
            "validation_flags": validation_flags,
            "notes_caveats": notes_caveats,
        }

        # Remove None optional envelope keys so schema stays tidy while keeping all 36 contractual keys.
        for env_key in ("source_id", "dataset_id"):
            if normalized.get(env_key) is None:
                normalized.pop(env_key, None)

        normalized["record_hash"] = compute_record_hash(normalized)
        normalized["observation_id"] = _clean_optional_str(
            raw.get("observation_id")
        ) or compute_observation_id(normalized)
        return normalized

    def validate_schema(self, observation: Mapping[str, Any]) -> list[str]:
        """Validate a single normalized observation against ``schemas/observation.schema.json``."""
        errors = sorted(self._validator.iter_errors(dict(observation)), key=lambda e: list(e.path))
        return [
            f"{'/'.join(str(p) for p in err.path) or '<root>'}: {err.message}" for err in errors
        ]

    def normalize_and_validate(
        self,
        records: Sequence[Mapping[str, Any]],
        *,
        is_synthetic: bool = False,
        data_label: str | None = None,
        **defaults: Any,
    ) -> NormalizedBatch:
        """Normalize a sequence of records and validate each against observation.schema.json."""
        batch = NormalizedBatch(
            is_synthetic=is_synthetic,
            data_label=data_label or (SYNTHETIC_MARKER if is_synthetic else None),
        )
        for idx, raw in enumerate(records):
            normalized = self.normalize_record(
                raw,
                is_synthetic=is_synthetic,
                data_label=data_label,
                **defaults,
            )
            if normalized.get("notes_caveats") and SYNTHETIC_MARKER in str(
                normalized["notes_caveats"]
            ).upper():
                batch.is_synthetic = True
                if batch.data_label is None:
                    batch.data_label = SYNTHETIC_MARKER

            errors = sorted(
                self._validator.iter_errors(normalized), key=lambda e: list(e.path)
            )
            if errors:
                batch.invalid_records.append(normalized)
                for err in errors:
                    batch.schema_errors.append(
                        SchemaValidationError(
                            index=idx,
                            observation_id=normalized.get("observation_id"),
                            path="/".join(str(p) for p in err.path) or "<root>",
                            message=err.message,
                        )
                    )
            else:
                batch.observations.append(normalized)
        return batch
