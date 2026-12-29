"""Canonical constants, status enums, and YAML/CSV reference loaders."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
CONFIG_DIR = REPO_ROOT / "config"

OBSERVATION_STATUS_VALUES: tuple[str, ...] = (
    "observed_positive",
    "observed_true_zero",
    "missing",
    "unreported",
    "confidential",
    "blocked",
    "source_error",
    "incompatible_classification",
    "incompatible_period",
    "incompatible_product",
    "incompatible_currency",
    "incompatible_unit",
    "estimated",
    "forecast",
    "stale",
    "pending_review",
    "rejected_update",
)

OBSERVATION_STATUS_SET: frozenset[str] = frozenset(OBSERVATION_STATUS_VALUES)

# Statuses representing observed numeric records eligible for headline totals.
OBSERVED_NUMERIC_STATUSES: frozenset[str] = frozenset(
    {"observed_positive", "observed_true_zero"}
)

# Statuses representing unavailable/non-numeric observations (must never coerce to 0).
NON_NUMERIC_STATUSES: frozenset[str] = frozenset(
    {
        "missing",
        "unreported",
        "confidential",
        "blocked",
        "source_error",
    }
)

# All 36 contractual fields from docs/03_data_dictionary.md §2 / schemas/observation.schema.json.
CONTRACTUAL_OBSERVATION_FIELDS: tuple[str, ...] = (
    "reporter_name_native",
    "reporter_code_native",
    "partner_name_native",
    "partner_code_native",
    "flow_code",
    "period_key",
    "frequency",
    "product_code_native",
    "product_desc_native",
    "classification_system",
    "classification_revision",
    "customs_regime",
    "native_value",
    "native_currency",
    "source_usd_value",
    "derived_usd_value",
    "fx_rate_used",
    "fx_source",
    "fx_period",
    "quantity_1",
    "quantity_1_unit",
    "quantity_2",
    "valuation_basis",
    "incoterm_basis",
    "re_export_indicator",
    "source_publisher",
    "dataset_name",
    "source_url",
    "retrieval_ts_utc",
    "publication_date",
    "vintage_id",
    "revision_status",
    "licence_status",
    "quality_status",
    "validation_flags",
    "notes_caveats",
)

# Optional technical envelope fields defined in schemas/observation.schema.json.
ENVELOPE_OBSERVATION_FIELDS: tuple[str, ...] = (
    "observation_id",
    "source_id",
    "dataset_id",
    "quantity_2_unit",
    "is_complete_period",
    "raw_artifact_id",
    "record_hash",
)

VALID_FLOW_CODES: frozenset[str] = frozenset(
    {"export", "import", "re_export", "re_import", "unspecified"}
)
VALID_FREQUENCIES: frozenset[str] = frozenset({"M", "A", "Q"})
VALID_CLASSIFICATION_SYSTEMS: frozenset[str] = frozenset(
    {"HS", "HSK", "CCC", "HTS10", "ScheduleB", "CN8", "JP_STAT", "GACC"}
)
VALID_CUSTOMS_REGIMES: frozenset[str] = frozenset(
    {"general", "special", "processing", "warehouse", "unspecified"}
)
VALID_QUANTITY_UNITS: frozenset[str] = frozenset({"kg", "units", "pieces", "pairs"})
VALID_QUANTITY_UNITS_WITH_UNKNOWN: frozenset[str] = VALID_QUANTITY_UNITS | {"unknown"}
VALID_VALUATION_BASES: frozenset[str] = frozenset(
    {"customs_value", "statistical_value", "fob", "cif", "unknown"}
)
VALID_INCOTERM_BASES: frozenset[str] = frozenset({"FOB", "CIF", "FAS", "mixed", "unknown"})
VALID_RE_EXPORT_INDICATORS: frozenset[str] = frozenset(
    {"direct_only", "re_export_only", "includes_re_export", "unspecified"}
)
VALID_REVISION_STATUSES: frozenset[str] = frozenset(
    {"initial", "revised", "provisional", "final", "withdrawn", "unknown"}
)
VALID_LICENCE_STATUSES: frozenset[str] = frozenset(
    {"permitted", "restricted", "ambiguous", "denied", "unresolved"}
)
VALID_FX_SOURCES: frozenset[str] = frozenset({"ECB", "BIS"})

# Aggregate entity IDs excluded from mutually exclusive shares / HHI sums.
AGGREGATE_ENTITY_IDS: frozenset[str] = frozenset({"WLD", "EU_AGG", "EU_28"})

# Non-mappable entity IDs displayed in the dedicated side rail.
NON_MAPPABLE_ENTITY_IDS: frozenset[str] = frozenset(
    {"WLD", "AREAS_NES", "CONFIDENTIAL", "EU_AGG"}
)

SYNTHETIC_MARKER = "SYNTHETIC"


def load_yaml(path: Path) -> dict[str, Any]:
    """Load a YAML mapping file with UTF-8 encoding."""
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data if isinstance(data, dict) else {}


def load_app_config(path: Path | None = None) -> dict[str, Any]:
    """Load config/app.yaml."""
    return load_yaml(path or (CONFIG_DIR / "app.yaml"))


def load_geography_entities(path: Path | None = None) -> dict[str, Any]:
    """Load config/geography/entities.yaml."""
    return load_yaml(path or (CONFIG_DIR / "geography" / "entities.yaml"))


def load_boundary_map(path: Path | None = None) -> dict[str, Any]:
    """Load config/geography/boundary_map.yaml."""
    return load_yaml(path or (CONFIG_DIR / "geography" / "boundary_map.yaml"))


def load_product_taxonomy(path: Path | None = None) -> dict[str, Any]:
    """Load config/taxonomy/product_taxonomy_v1.yaml."""
    return load_yaml(path or (CONFIG_DIR / "taxonomy" / "product_taxonomy_v1.yaml"))


def load_concordance(path: Path | None = None) -> list[dict[str, str]]:
    """Load config/taxonomy/concordance_hs2022_national.csv."""
    target = path or (CONFIG_DIR / "taxonomy" / "concordance_hs2022_national.csv")
    with target.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def build_geo_lookup(entities_cfg: dict[str, Any] | None = None) -> dict[str, str]:
    """Build a lookup mapping native codes/names (exact & uppercased) to entity_id.

    Preserves leading zeros for string numeric codes (e.g. '410', '000').
    """
    cfg = entities_cfg if entities_cfg is not None else load_geography_entities()
    lookup: dict[str, str] = {}
    for entity in cfg.get("entities", []):
        entity_id = str(entity["entity_id"])
        keys = [entity_id, str(entity.get("name_en") or "")]
        for field_name in ("iso2", "iso3", "m49"):
            val = entity.get(field_name)
            if val is not None and str(val).strip():
                keys.append(str(val).strip())
        # Common trade-data aliases for special entities
        if entity_id == "WLD":
            keys.extend(["World", "W00", "0", "000", "ALL"])
        elif entity_id == "AREAS_NES":
            keys.extend(["Areas, nes", "Areas, not elsewhere specified", "NES", "899"])
        elif entity_id == "CONFIDENTIAL":
            keys.extend(["Confidential", "CONF", "S19", "XX"])
        elif entity_id == "EU_AGG":
            keys.extend(["EU", "EU27", "EU27_2020", "European Union"])
        for key in keys:
            cleaned = key.strip()
            if cleaned:
                lookup[cleaned] = entity_id
                lookup[cleaned.upper()] = entity_id
    # ISO 3166 aliases from i18n-iso-countries codes.json. Curated IDs take precedence.
    import json
    aliases = json.loads((CONFIG_DIR / "geography/iso3166.json").read_text(encoding="utf8"))
    for short, long in {
        **aliases,
        "EL": "GRC",
        "UK": "GBR",
        "XS": "SRB",
        # Eurostat Geonomenclature special codes (Spain reports these explicitly):
        # QR = stores & provisions (intra-EU); XC = Ceuta; XL = Melilla.
        "QR": "AREAS_NES",
        "XC": "AREAS_NES",
        "XL": "AREAS_NES",
    }.items():
        lookup.setdefault(short, lookup.get(long, long))
        lookup.setdefault(long, long)
    return lookup
