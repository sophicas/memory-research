"""Wave 1 keyless real-data normalizer and REAL_PARTIAL snapshot builder.

Ingests a bounded, polite read-only pull strictly from the 3 verified keyless
Wave 1 sources:
  - ``fx_ecb`` (ECB EXR reference rates, non-TWD currencies only)
  - ``trade_eurostat_comext`` (DS-045409, EU-27 and member states kept separate)
  - ``trade_sg_singstat`` (T010001, Thousand SGD, domestic exports vs re-exports)

Hard guardrails:
  - ``config/app.yaml`` defaults remain ``gate_1_approved: false`` and
    ``live_ingestion_enabled: false``.
  - Execution requires explicit ``allow_wave1_keyless=True`` (CLI
    ``--allow-wave1-keyless``).
  - Native values and units are preserved in ``observations_normalized``;
    derived USD & kg are computed strictly in ``trade_observations_derived``
    without overwriting native columns.
  - Snapshots are stamped ``is_synthetic=False`` and ``data_label="REAL_PARTIAL"``
    and NEVER substitute synthetic fixtures on live HTTP failures.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from memory_intel.audit.log import AuditLog, DeletionLog
from memory_intel.backups.manager import BackupManager
from memory_intel.core.constants import build_geo_lookup
from memory_intel.derived import DerivedIndicatorBuilder
from memory_intel.ingestion.adapters.fx import ECBFxAdapter
from memory_intel.ingestion.adapters.trade import EurostatComextAdapter, SingaporeStatAdapter
from memory_intel.ingestion.base import SourceConfig
from memory_intel.ingestion.errors import (
    AdapterFetchError,
    BlockedSourceError,
    GateNotApprovedError,
    IngestionError,
)
from memory_intel.ingestion.raw_writer import RawArtifactWriter
from memory_intel.mirror import MirrorComparisonEngine
from memory_intel.normalization import ObservationNormalizer
from memory_intel.snapshots.builder import SnapshotBuilder
from memory_intel.storage.duckdb_backend import DuckDBStorageBackend
from memory_intel.validation import QuarantineQueue, ValidationEngine, ValidationThresholds

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent

WAVE1_ALLOWLIST: tuple[str, ...] = (
    "fx_ecb",
    "trade_eurostat_comext",
    "trade_sg_singstat",
)
DEFAULT_ECB_CURRENCIES: tuple[str, ...] = ("USD", "SGD", "JPY", "KRW", "CNY", "HKD")
DEFAULT_WAVE1_PRODUCTS: tuple[str, ...] = ("854232", "852351")
DEFAULT_EUROSTAT_REPORTERS: tuple[str, ...] = ("EU27_2020",)

_MONTH_ABBR: dict[str, str] = {
    "jan": "01",
    "feb": "02",
    "mar": "03",
    "apr": "04",
    "may": "05",
    "jun": "06",
    "jul": "07",
    "aug": "08",
    "sep": "09",
    "oct": "10",
    "nov": "11",
    "dec": "12",
}

_EUROSTAT_FLOW_MAP: dict[str, tuple[str, str, str]] = {
    "1": ("import", "CIF", "cif"),
    "2": ("export", "FOB", "fob"),
}

# Official T010001 market spellings. Keep multi-economy regions out of country totals.
# Enterprise Singapore StatLink glossary §8. Residual areas are not partners.
SINGSTAT_RESIDUALS = frozenset({"OC ASIA", "OC AFRICA"})
SINGSTAT_REGIONS = frozenset({
    "APEC", "ASEAN", "CARRIBBEAN", "CARIBBEAN", "CENTRAL ASIA", "CLMV", "EAST ASIA + TAIWAN",
    "EUROPEAN UNION", "GCC", "LATIN AMERICA", "MIDDLE EAST", "NAFTA", "SOUTH ASIA",
})
SINGSTAT_MARKETS = {
    # SingStat country codes distinguish Congo (CG) from DR Congo (CD).
    # https://www.singstat.gov.sg/-/media/files/survey-forms/sianote.pdf
    "CONGO": ("CG", "COG"),
    "CONGO, THE DEMOCRATIC REPUBLIC OF THE": ("CD", "COD"),
    "COTE D'IVOIRE": ("CI", "CIV"),
    "FRENCH GUIANA": ("GF", "GUF"),
    "GUINEA BISSAU": ("GW", "GNB"),
    "IRAN (ISLAMIC REPUBLIC OF)": ("IR", "IRN"),
    "MACEDONIA": ("MK", "MKD"),
    "PITCAIRN": ("PN", "PCN"),
    "ST. HELENA": ("SH", "SHN"),
    "SWAZILAND": ("SZ", "SWZ"),
    "US MINOR OUTLYING ISLANDS": ("UM", "UMI"),
    "VATICAN (HOLY SEE)": ("VA", "VAT"),
    "BAHAMAS": ("BS", "BHS"),
    "COCOS (KEELING) ISLANDS": ("CC", "CCK"),
    "RUSSIAN FEDERATION": ("RU", "RUS"),
    "WALLIS AND FUTUNA ISLANDS": ("WF", "WLF"),
    "MAINLAND CHINA": ("CN", "CHN"),
    "BRUNEI DARUSSALAM": ("BN", "BRN"),
    "LAO PEOPLE'S DEMOCRATIC REPUBLIC": ("LA", "LAO"),
    "MACAO": ("MO", "MAC"),
    "NORWAY": ("NO", "NOR"),
    "TIMOR-LESTE": ("TL", "TLS"),
    "TÜRKIYE": ("TR", "TUR"),
    "VIET NAM": ("VN", "VNM"),
}

_SINGSTAT_TRADE_TYPE_MAP: dict[str, tuple[str, str, str, str]] = {
    "DOMESTIC EXPORTS": ("export", "direct_only", "FOB", "fob"),
    "RE-EXPORTS": ("re_export", "re_export_only", "FOB", "fob"),
    "IMPORTS": ("import", "unspecified", "CIF", "cif"),
    "MERCHANDISE IMPORTS": ("import", "unspecified", "CIF", "cif"),
}

_RE_YYYY_MM = re.compile(r"^([0-9]{4})-(0[1-9]|1[0-2])$")
_RE_YYYY_M_MM = re.compile(r"^([0-9]{4})M(0[1-9]|1[0-2])$", re.IGNORECASE)
_RE_YYYY_MON = re.compile(r"^([0-9]{4})\s+([A-Za-z]{3})$")
_RE_YYYY = re.compile(r"^([0-9]{4})$")


def _utc_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_vintage(prefix: str = "v") -> str:
    return f"{prefix}{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}"


def _unique_artifact_id(prefix: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", prefix).strip("_")
    return f"{cleaned}_{uuid.uuid4().hex[:8]}"


def _apply_wave1_source_override(
    config: SourceConfig,
    *,
    allow_wave1_keyless: bool = False,
) -> SourceConfig:
    """Apply a strictly scoped in-memory rights override for allowlisted Wave 1 sources.

    Only applies when ``allow_wave1_keyless is True``, ``source_id`` is in
    ``WAVE1_ALLOWLIST``, and the source is not blocked. Never mutates YAML files
    or global ``config/app.yaml``.
    """
    if allow_wave1_keyless is not True:
        return config
    if config.source_id not in WAVE1_ALLOWLIST:
        raise GateNotApprovedError(
            config.source_id,
            f"Source {config.source_id!r} is not in WAVE1_ALLOWLIST {WAVE1_ALLOWLIST}.",
        )
    if config.is_blocked:
        raise BlockedSourceError(
            config.source_id,
            f"Blocked source {config.source_id!r} cannot be overridden for Wave 1 keyless pulls.",
        )
    return replace(config, rights_decision_status="permitted")


def _load_source_config(
    source_id: str,
    config_dir: Path | None = None,
    *,
    allow_wave1_keyless: bool = False,
) -> SourceConfig:
    if source_id not in WAVE1_ALLOWLIST:
        raise ValueError(
            f"Source {source_id!r} is not in WAVE1_ALLOWLIST {WAVE1_ALLOWLIST}"
        )
    cfg_root = config_dir or (REPO_ROOT / "config" / "sources")
    path = cfg_root / f"{source_id}.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Invalid source config YAML: {path}")
    cfg = SourceConfig.from_dict(data)
    return _apply_wave1_source_override(cfg, allow_wave1_keyless=allow_wave1_keyless)


def _dim_get(record: Mapping[str, Any], *keys: str) -> Any:
    lowered = {str(k).lower(): v for k, v in record.items()}
    for key in keys:
        if key in record:
            return record[key]
        if key.lower() in lowered:
            return lowered[key.lower()]
    return None


def parse_eurostat_period(raw: Any) -> str | None:
    """Normalize Eurostat period strings (``2025-11``, ``2025M11``, ``2025``)."""
    text = str(raw or "").strip()
    if not text:
        return None
    if _RE_YYYY_MM.match(text):
        return text
    m = _RE_YYYY_M_MM.match(text)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    if _RE_YYYY.match(text):
        return text
    return None


def parse_singstat_period(raw: Any) -> str | None:
    """Parse SingStat period strings such as ``'2025 Nov'`` into ``'2025-11'``."""
    text = str(raw or "").strip()
    if not text:
        return None
    if _RE_YYYY_MM.match(text):
        return text
    m = _RE_YYYY_MON.match(text)
    if m:
        month = _MONTH_ABBR.get(m.group(2).lower())
        if month:
            return f"{m.group(1)}-{month}"
    if _RE_YYYY.match(text):
        return text
    return None


def period_to_singstat_time_filter(period: str) -> str:
    """Convert ``YYYY-MM`` to SingStat ``YYYY Mon`` timeFilter format."""
    m = _RE_YYYY_MM.match(period.strip())
    if not m:
        return period.strip()
    year, month = m.group(1), m.group(2)
    abbr_map = {v: k.title() for k, v in _MONTH_ABBR.items()}
    return f"{year} {abbr_map[month]}"


def _period_frequency(period_key: str) -> str:
    return "M" if _RE_YYYY_MM.match(period_key) else "A"


def build_ecb_cross_rates(
    records: Sequence[Mapping[str, Any]],
    *,
    vintage_id: str,
    is_synthetic: bool = False,
) -> list[dict[str, Any]]:
    """Build exact period-average ``fx_rates`` rows from parsed ECB EXR records.

    Rules:
      - ``TWD`` is explicitly excluded (absent from ECB reference rates).
      - Given ``rate(CCY/EUR, p)`` and ``rate(USD/EUR, p)`` for the exact same
        period ``p``:
          * ``EUR``: ``usd_per_native = rate(USD/EUR, p)``
          * ``CCY != EUR``: ``usd_per_native = rate(USD/EUR, p) / rate(CCY/EUR, p)``
      - Only emits rows when both rates exist and are strictly ``> 0``.
      - NEVER carries forward rates across periods.
    """
    rates_by_period: dict[str, dict[str, tuple[float, str]]] = {}
    for rec in records:
        currency = str(rec.get("currency") or "").strip().upper()
        base = str(rec.get("base_currency") or "EUR").strip().upper()
        period_key = str(rec.get("period") or "").strip()
        freq = str(rec.get("freq") or _period_frequency(period_key)).strip().upper()
        raw_rate = rec.get("rate")

        if not currency or currency == "TWD":
            continue
        if base != "EUR" or not period_key or raw_rate is None:
            continue
        try:
            rate_val = float(raw_rate)
        except (TypeError, ValueError):
            continue
        if rate_val <= 0:
            continue
        rates_by_period.setdefault(period_key, {})[currency] = (rate_val, freq)

    output: list[dict[str, Any]] = []
    for period_key in sorted(rates_by_period):
        ccy_map = rates_by_period[period_key]
        usd_entry = ccy_map.get("USD")
        if usd_entry is None:
            continue
        usd_per_eur, usd_freq = usd_entry
        if usd_per_eur <= 0:
            continue

        output.append(
            {
                "currency": "EUR",
                "period_key": period_key,
                "frequency": usd_freq,
                "usd_per_native": usd_per_eur,
                "fx_source": "ECB",
                "publication_date": None,
                "vintage_id": vintage_id,
                "is_synthetic": bool(is_synthetic),
                "notes": "ECB period-average reference rate (USD per 1 EUR).",
            }
        )
        for currency in sorted(ccy_map):
            if currency in {"USD", "EUR", "TWD"}:
                continue
            ccy_per_eur, ccy_freq = ccy_map[currency]
            if ccy_per_eur <= 0:
                continue
            output.append(
                {
                    "currency": currency,
                    "period_key": period_key,
                    "frequency": ccy_freq,
                    "usd_per_native": usd_per_eur / ccy_per_eur,
                    "fx_source": "ECB",
                    "publication_date": None,
                    "vintage_id": vintage_id,
                    "is_synthetic": bool(is_synthetic),
                    "notes": f"ECB period-average cross-rate: (USD/EUR) / ({currency}/EUR).",
                }
            )
    return output


def _eurostat_join_key(rec: Mapping[str, Any]) -> tuple[str, str, str, str, str]:
    reporter = str(_dim_get(rec, "reporter") or "").strip().upper()
    partner = str(_dim_get(rec, "partner") or "").strip().upper()
    product = str(_dim_get(rec, "product") or "").strip()
    flow = str(_dim_get(rec, "flow") or "").strip()
    period = parse_eurostat_period(_dim_get(rec, "time", "time_period", "TIME_PERIOD")) or ""
    return (reporter, partner, product, flow, period)


def normalize_eurostat_records(
    value_records: Sequence[Mapping[str, Any]],
    qty_records: Sequence[Mapping[str, Any]] | None = None,
    *,
    vintage_id: str,
    raw_artifact_id: str | None = None,
    source_url: str = EurostatComextAdapter.base_url,
    retrieval_ts_utc: str | None = None,
    geo_lookup: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Convert parsed Eurostat Comext DS-045409 records into normalizer-ready dicts.

    Preserves:
      - Native currency ``EUR`` (``VALUE_IN_EUROS``), ``source_usd_value=None``.
      - Quantity preserved natively as ``100kg`` (``QUANTITY_IN_100KG``)
        on matching ``(reporter, partner, product, flow, time)`` keys;
        converted to ``kg`` (``x100.0``) strictly in the derived layer.
      - Flow ``"1"`` → ``import`` (CIF), ``"2"`` → ``export`` (FOB).
      - ``EU27_2020`` / ``EU`` kept strictly separate from individual member states.
      - Status ``":"`` or ``None`` value → ``quality_status="missing"`` (never ``0``).
    """
    _ = geo_lookup  # Reserved for caller symmetry; native codes preserved verbatim.
    qty_by_key: dict[tuple[str, str, str, str, str], float] = {}
    for qrec in qty_records or ():
        status_flag = str(qrec.get("status_flag") or "").strip()
        qval = qrec.get("value")
        if status_flag == ":" or status_flag.lower() == "c" or qval is None:
            continue
        try:
            q_num = float(qval)
        except (TypeError, ValueError):
            continue
        if q_num < 0:
            continue
        key = _eurostat_join_key(qrec)
        if all(key):
            # A03: keep QUANTITY_IN_100KG strictly native here; conversion to kg belongs in derived layer.
            qty_by_key[key] = q_num

    ts = retrieval_ts_utc or _utc_iso()
    normalized_inputs: list[dict[str, Any]] = []
    for rec in value_records:
        key = _eurostat_join_key(rec)
        reporter, partner, product, flow_raw, period_key = key
        if not reporter or not partner or not product or not period_key:
            continue
        flow_meta = _EUROSTAT_FLOW_MAP.get(flow_raw)
        if flow_meta is None:
            continue
        flow_code, incoterm_basis, valuation_basis = flow_meta

        status_flag = str(rec.get("status_flag") or "").strip()
        raw_val = rec.get("value")
        native_value: float | None = None
        quality_status: str

        if status_flag == ":":
            quality_status = "missing"
        elif status_flag.lower() == "c":
            quality_status = "confidential"
        elif raw_val is None:
            quality_status = "missing"
        else:
            try:
                parsed = float(raw_val)
            except (TypeError, ValueError):
                parsed = None
            if parsed is None:
                quality_status = "missing"
            else:
                native_value = parsed
                if parsed == 0:
                    quality_status = "observed_true_zero"
                elif parsed > 0:
                    quality_status = "observed_positive"
                else:
                    quality_status = "pending_review"

        qty_native_100kg = qty_by_key.get(key)
        notes = ["Native unit: VALUE_IN_EUROS"]
        if reporter in {"EU27_2020", "EU", "EU27"}:
            notes.append("EU aggregate kept separate from individual member states.")
        if qty_native_100kg is not None:
            notes.append("Quantity kept native in QUANTITY_IN_100KG (100kg units; convert in derived layer).")
        if status_flag and status_flag not in {"", ":"}:
            notes.append(f"Eurostat status_flag={status_flag}")

        normalized_inputs.append(
            {
                "source_id": "trade_eurostat_comext",
                "dataset_id": "DS-045409",
                "raw_artifact_id": raw_artifact_id,
                "reporter_name_native": reporter,
                "reporter_code_native": reporter,
                "partner_name_native": partner,
                "partner_code_native": partner,
                "flow_code": flow_code,
                "period_key": period_key,
                "frequency": _period_frequency(period_key),
                "product_code_native": product,
                "product_desc_native": None,
                "classification_system": "HS",
                "classification_revision": "HS2022",
                "customs_regime": "unspecified",
                "native_value": native_value,
                "native_currency": "EUR",
                "source_usd_value": None,
                "derived_usd_value": None,
                "fx_rate_used": None,
                "fx_source": None,
                "fx_period": None,
                "quantity_1": qty_native_100kg,
                "quantity_1_unit": "100kg" if qty_native_100kg is not None else None,
                "quantity_2": None,
                "quantity_2_unit": None,
                "valuation_basis": valuation_basis,
                "incoterm_basis": incoterm_basis,
                "re_export_indicator": "unspecified",
                "source_publisher": "Eurostat (European Commission)",
                "dataset_name": "Comext International Trade in Goods (DS-045409)",
                "source_url": source_url,
                "retrieval_ts_utc": ts,
                "publication_date": None,
                "vintage_id": vintage_id,
                "revision_status": "provisional",
                "licence_status": "permitted",
                "quality_status": quality_status,
                "validation_flags": [],
                "is_complete_period": True,
                "notes_caveats": " ".join(notes),
            }
        )
    return normalized_inputs


def normalize_singstat_records(
    records: Sequence[Mapping[str, Any]],
    *,
    vintage_id: str,
    raw_artifact_id: str | None = None,
    source_url: str = f"{SingaporeStatAdapter.base_url}/T010001",
    retrieval_ts_utc: str | None = None,
    geo_lookup: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Convert parsed SingStat ``T010001`` records into normalizer-ready dicts.

    Preserves:
      - Native unit provenance explicitly: ``Thousand SGD`` scaled ``x1000.0``
        to exact ``SGD`` in ``native_value`` with ``source_usd_value=None`` and
        an explicit ``notes_caveats`` annotation.
      - Strict separation of ``DOMESTIC EXPORTS`` (``export`` / ``direct_only`` /
        FOB), ``RE-EXPORTS`` (``re_export`` / ``re_export_only`` / FOB), and
        ``IMPORTS`` (``import`` / ``unspecified`` / CIF).
      - ``"na"`` / ``None`` values → ``quality_status="missing"`` (never ``0``).
    """
    lookup = geo_lookup if geo_lookup is not None else build_geo_lookup()
    ts = retrieval_ts_utc or _utc_iso()
    normalized_inputs: list[dict[str, Any]] = []

    for rec in records:
        trade_type = str(rec.get("trade_type_native") or "").strip().upper()
        type_meta = _SINGSTAT_TRADE_TYPE_MAP.get(trade_type)
        if type_meta is None:
            # Skip aggregate rows such as TOTAL EXPORTS to prevent double-counting.
            continue
        flow_code, re_export_indicator, incoterm_basis, valuation_basis = type_meta

        period_key = parse_singstat_period(rec.get("period_native"))
        product_code = str(rec.get("product_code_native") or "").strip()
        partner_name = str(rec.get("partner_name_native") or "").strip()
        if not period_key or not product_code or not partner_name:
            continue

        partner_code = (
            SINGSTAT_MARKETS.get(partner_name.upper(), (None, None))[1]
            or lookup.get(partner_name)
            or lookup.get(partner_name.upper())
            or lookup.get(partner_name.title())
            or partner_name.upper()
        )

        raw_val = rec.get("value")
        native_value: float | None = None
        if raw_val is None:
            quality_status = "missing"
        else:
            try:
                parsed = float(raw_val)
            except (TypeError, ValueError):
                parsed = None
            if parsed is None:
                quality_status = "missing"
            else:
                native_value = parsed * 1000.0
                if native_value == 0:
                    quality_status = "observed_true_zero"
                elif native_value > 0:
                    quality_status = "observed_positive"
                else:
                    quality_status = "pending_review"

        unit_label = str(rec.get("unit_measurement") or "Thousand Dollars").strip()
        notes = [
            f"Native unit: Thousand SGD (scaled x1000 to exact SGD; source unitMeasurement={unit_label!r})."
        ]
        if trade_type == "DOMESTIC EXPORTS":
            notes.append("Domestic exports kept separate from re-exports.")
        elif trade_type == "RE-EXPORTS":
            notes.append("Re-exports kept separate from domestic exports.")

        normalized_inputs.append(
            {
                "source_id": "trade_sg_singstat",
                "dataset_id": str(rec.get("table_id") or "T010001"),
                "raw_artifact_id": raw_artifact_id,
                "reporter_name_native": "Singapore",
                "reporter_code_native": "SGP",
                "partner_name_native": partner_name,
                "partner_code_native": partner_code,
                "flow_code": flow_code,
                "period_key": period_key,
                "frequency": _period_frequency(period_key),
                "product_code_native": product_code,
                "product_desc_native": str(rec.get("hs8_native") or rec.get("hs6_native") or "") or None,
                "classification_system": "HS",
                "classification_revision": "HS2022",
                "customs_regime": "unspecified",
                "native_value": native_value,
                "native_currency": "SGD",
                "source_usd_value": None,
                "derived_usd_value": None,
                "fx_rate_used": None,
                "fx_source": None,
                "fx_period": None,
                "quantity_1": None,
                "quantity_1_unit": None,
                "quantity_2": None,
                "quantity_2_unit": None,
                "valuation_basis": valuation_basis,
                "incoterm_basis": incoterm_basis,
                "re_export_indicator": re_export_indicator,
                "source_publisher": "Singapore Department of Statistics (SingStat)",
                "dataset_name": "Detailed Merchandise Trade (T010001)",
                "source_url": source_url,
                "retrieval_ts_utc": ts,
                "publication_date": None,
                "vintage_id": vintage_id,
                "revision_status": "provisional",
                "licence_status": "permitted",
                "quality_status": quality_status,
                "validation_flags": [],
                "is_complete_period": True,
                "notes_caveats": " ".join(notes),
            }
        )
    return normalized_inputs


@dataclass
class Wave1BuildResult:
    """Structured result returned by :func:`build_wave1_snapshot`."""

    status: str
    snapshot_id: str | None
    data_label: str
    is_synthetic: bool
    promoted: bool
    last_good_snapshot_id: str | None
    backup_path: str | None
    source_outcomes: dict[str, dict[str, Any]] = field(default_factory=dict)
    raw_artifacts: list[str] = field(default_factory=list)
    row_counts: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    manifest: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "snapshot_id": self.snapshot_id,
            "data_label": self.data_label,
            "is_synthetic": self.is_synthetic,
            "promoted": self.promoted,
            "last_good_snapshot_id": self.last_good_snapshot_id,
            "backup_path": self.backup_path,
            "source_outcomes": self.source_outcomes,
            "raw_artifacts": self.raw_artifacts,
            "row_counts": self.row_counts,
            "warnings": self.warnings,
        }


def expand_months(periods: Sequence[str]) -> tuple[str, ...]:
    """Expand inclusive YYYY-MM:YYYY-MM ranges without permitting unbounded queries."""
    months: set[int] = set()
    for spec in periods:
        parts = spec.strip().split(":")
        if len(parts) > 2 or not all(re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", p) for p in parts):
            raise ValueError("Expected YYYY-MM or YYYY-MM:YYYY-MM")
        indices = [int(p[:4]) * 12 + int(p[-2:]) - 1 for p in parts]
        if indices[-1] < indices[0]:
            raise ValueError("Reversed month range")
        months.update(range(indices[0], indices[-1] + 1))
    if not months or max(months) - min(months) >= 24:
        raise ValueError("Wave 1 requires a window of 1 to 24 months")
    return tuple(f"{m // 12:04d}-{m % 12 + 1:02d}" for m in sorted(months))


def build_wave1_snapshot(
    *,
    allow_wave1_keyless: bool = False,
    data_dir: str | Path = REPO_ROOT / "data",
    backups_dir: str | Path = REPO_ROOT / "backups",
    periods: Sequence[str] = ("2025-11",),
    products: Sequence[str] = DEFAULT_WAVE1_PRODUCTS,
    eurostat_reporters: Sequence[str] = DEFAULT_EUROSTAT_REPORTERS,
    singstat_time_filter: str | None = None,
    singstat_max_pages: int = 12,
    fx_currencies: Sequence[str] = DEFAULT_ECB_CURRENCIES,
    promote: bool = False,
    auto_backup: bool = True,
    actor: str = "cli",
    transports: Mapping[str, httpx.BaseTransport] | None = None,
) -> Wave1BuildResult:
    """Fetch bounded keyless Wave 1 data, normalize, derive, validate, and build a REAL_PARTIAL snapshot.

    Never modifies ``config/app.yaml``. Raises :class:`GateNotApprovedError`
    unless ``allow_wave1_keyless=True`` is explicitly provided.
    """
    if allow_wave1_keyless is not True:
        raise GateNotApprovedError(
            "wave1",
            "Explicit allow_wave1_keyless=True (--allow-wave1-keyless) is required. "
            "config/app.yaml remains strictly Gate 1 closed.",
        )

    sorted_periods = expand_months(periods)
    eurostat_reporters = tuple(dict.fromkeys(r.strip().upper() for r in eurostat_reporters))
    products = tuple(dict.fromkeys(p.strip() for p in products))
    if not products or not all(re.fullmatch(r"[0-9]{6}", p) for p in products):
        raise ValueError("Expected one or more HS6 products")
    if not eurostat_reporters or not all(
        r == "EU27_2020" or re.fullmatch(r"[A-Z]{2}", r) for r in eurostat_reporters
    ):
        raise ValueError("Expected EU27_2020 or individual reporter codes")
    if len(eurostat_reporters) > 1 and {"EU27_2020", "EU"} & set(eurostat_reporters):
        raise ValueError("Build separate snapshots for EU aggregates and individual reporters")
    data_path = Path(data_dir)
    backups_path = Path(backups_dir)
    raw_writer = RawArtifactWriter(data_path / "raw")
    audit_log = AuditLog(data_path / "audit" / "audit_log.jsonl")
    deletion_log = DeletionLog(data_path / "audit" / "deletions.jsonl", audit_log=audit_log)
    snapshot_builder = SnapshotBuilder(
        data_path / "snapshots",
        audit_log=audit_log,
        deletion_log=deletion_log,
    )
    backup_manager = BackupManager(
        data_path,
        backups_path,
        audit_log=audit_log,
        deletion_log=deletion_log,
    )

    # Strictly scoped in-memory gate override ONLY for the 3 allowlisted keyless sources (A02: both flags required).
    wave1_app_config = {"gate_status": {"gate_1_approved": True, "live_ingestion_enabled": True}}
    vintage_id = _utc_vintage("v")
    transport_map = dict(transports or {})
    start_period = sorted_periods[0] if sorted_periods else None
    end_period = sorted_periods[-1] if sorted_periods else None

    failed_cells: list[str] = []
    source_outcomes: dict[str, dict[str, Any]] = {}
    source_vintages: dict[str, str] = {}
    raw_artifacts: list[str] = []
    warnings: list[str] = []
    raw_observations: list[dict[str, Any]] = []
    fx_rates: list[dict[str, Any]] = []
    geo_lookup = build_geo_lookup()

    # 1. ECB FX (non-TWD only)
    ecb_currencies = tuple(c.strip().upper() for c in fx_currencies if c.strip().upper() != "TWD")
    if len(ecb_currencies) != len(fx_currencies):
        warnings.append("TWD excluded from fx_ecb query (absent from ECB reference rates).")
    try:
        ecb_cfg = _load_source_config("fx_ecb", allow_wave1_keyless=True)
        ecb_adapter = ECBFxAdapter(
            ecb_cfg,
            app_config=wave1_app_config,
            transport=transport_map.get("fx_ecb"),
            raw_writer=raw_writer,
        )
        ecb_res = ecb_adapter.fetch(
            vintage_id,
            freq="M",
            currencies=ecb_currencies,
            start_period=start_period,
            end_period=end_period,
            fmt="jsondata",
        )
        ref = raw_writer.write(
            source_id="fx_ecb",
            vintage=vintage_id,
            artifact_id=_unique_artifact_id(f"ecb_exr_{start_period or 'all'}_{end_period or 'all'}"),
            ext="json",
            payload=ecb_res.body,
            url=ecb_res.url,
            params=ecb_res.params,
            http_status=ecb_res.http_status,
            content_type=ecb_res.content_type,
            retrieved_at=ecb_res.retrieved_at,
            is_synthetic=ecb_res.is_synthetic,
        )
        raw_artifacts.append(str(ref.data_path))
        fx_rates = build_ecb_cross_rates(ecb_res.records, vintage_id=vintage_id, is_synthetic=False)
        source_vintages["fx_ecb"] = vintage_id
        source_outcomes["fx_ecb"] = {
            "status": "ok",
            "http_status": ecb_res.http_status,
            "row_count": len(fx_rates),
            "error": None,
            "vintage": vintage_id,
        }
    except (IngestionError, httpx.HTTPError, ValueError) as exc:
        status_code = getattr(exc, "status_code", None)
        msg = str(exc)
        warnings.append(f"fx_ecb failed (no synthetic substitution): {msg}")
        source_outcomes["fx_ecb"] = {
            "status": "error",
            "http_status": status_code,
            "row_count": 0,
            "error": msg,
            "vintage": vintage_id,
        }

    # 2. Eurostat Comext DS-045409 (VALUE_IN_EUROS + QUANTITY_IN_100KG)
    try:
        eu_cfg = _load_source_config("trade_eurostat_comext", allow_wave1_keyless=True)
        eu_adapter = EurostatComextAdapter(
            eu_cfg,
            app_config=wave1_app_config,
            transport=transport_map.get("trade_eurostat_comext"),
            raw_writer=raw_writer,
        )
        eu_rows_total = 0
        eu_last_status: int | None = None
        for product in products:
            for reporter in eurostat_reporters:
                for period in sorted_periods:
                    try:
                        val_res = eu_adapter.fetch(
                            vintage_id,
                            product=product,
                            reporter=reporter,
                            time_period=period,
                            indicators="VALUE_IN_EUROS",
                        )
                    except (IngestionError, httpx.HTTPError, ValueError) as exc:
                        failed_cells.append(f"{reporter}/{product}/{period}")
                        warnings.append(f"Eurostat value unavailable for {failed_cells[-1]}: {exc}")
                        continue
                    eu_last_status = val_res.http_status
                    val_ref = raw_writer.write(
                        source_id="trade_eurostat_comext",
                        vintage=vintage_id,
                        artifact_id=_unique_artifact_id(
                            f"eurostat_val_{reporter}_{product}_{period or 'all'}"
                        ),
                        ext="json",
                        payload=val_res.body,
                        url=val_res.url,
                        params=val_res.params,
                        http_status=val_res.http_status,
                        content_type=val_res.content_type,
                        retrieved_at=val_res.retrieved_at,
                        is_synthetic=val_res.is_synthetic,
                    )
                    raw_artifacts.append(str(val_ref.data_path))

                    qty_records: list[dict[str, Any]] = []
                    try:
                        qty_res = eu_adapter.fetch(
                            vintage_id,
                            product=product,
                            reporter=reporter,
                            time_period=period,
                            indicators="QUANTITY_IN_100KG",
                        )
                        qty_ref = raw_writer.write(
                            source_id="trade_eurostat_comext",
                            vintage=vintage_id,
                            artifact_id=_unique_artifact_id(
                                f"eurostat_qty_{reporter}_{product}_{period or 'all'}"
                            ),
                            ext="json",
                            payload=qty_res.body,
                            url=qty_res.url,
                            params=qty_res.params,
                            http_status=qty_res.http_status,
                            content_type=qty_res.content_type,
                            retrieved_at=qty_res.retrieved_at,
                            is_synthetic=qty_res.is_synthetic,
                        )
                        raw_artifacts.append(str(qty_ref.data_path))
                        qty_records = qty_res.records
                    except (IngestionError, httpx.HTTPError, ValueError) as qty_exc:
                        warnings.append(
                            f"Eurostat QUANTITY_IN_100KG unavailable for {reporter}/{product}/{period}: {qty_exc}"
                        )

                    norm_eu = normalize_eurostat_records(
                        val_res.records,
                        qty_records,
                        vintage_id=vintage_id,
                        raw_artifact_id=val_ref.metadata.artifact_id,
                        source_url=val_res.url,
                        retrieval_ts_utc=val_res.retrieved_at,
                        geo_lookup=geo_lookup,
                    )
                    expected = (reporter, product, period)
                    returned = {
                        (row["reporter_code_native"], row["product_code_native"], row["period_key"])
                        for row in norm_eu
                    }
                    if returned != {expected}:
                        warnings.append(f"Missing or unexpected Eurostat scope for {reporter}/{product}/{period}")
                        failed_cells.append(f"{reporter}/{product}/{period}")
                        continue
                    if not any(row["native_value"] is not None for row in norm_eu):
                        failed_cells.append(f"{reporter}/{product}/{period}")
                    raw_observations.extend(norm_eu)
                    eu_rows_total += len(norm_eu)

        source_vintages["trade_eurostat_comext"] = vintage_id
        source_outcomes["trade_eurostat_comext"] = {
            "status": ("partial" if eu_rows_total else "error") if failed_cells else "ok",
            "http_status": eu_last_status,
            "row_count": eu_rows_total,
            "error": f"{len(failed_cells)} missing Eurostat slices" if failed_cells else None,
            "vintage": vintage_id,
        }
    except (IngestionError, httpx.HTTPError, ValueError) as exc:
        status_code = getattr(exc, "status_code", None)
        msg = str(exc)
        warnings.append(f"trade_eurostat_comext failed (no synthetic substitution): {msg}")
        source_outcomes["trade_eurostat_comext"] = {
            "status": "error",
            "http_status": status_code,
            "row_count": 0,
            "error": msg,
            "vintage": vintage_id,
        }

    sg_rows_total = 0
    missing_sg: list[str] = []
    # 3. SingStat T010001 (cursor pagination, HS prefixes filtered)
    try:
        sg_cfg = _load_source_config("trade_sg_singstat", allow_wave1_keyless=True)
        sg_adapter = SingaporeStatAdapter(
            sg_cfg,
            app_config=wave1_app_config,
            transport=transport_map.get("trade_sg_singstat"),
            raw_writer=raw_writer,
        )
        time_filters = (
            [singstat_time_filter]
            if singstat_time_filter
            else [period_to_singstat_time_filter(p) for p in sorted_periods]
        )
        sg_last_status: int | None = None
        hs_prefixes = tuple(p.strip() for p in products if p.strip())

        for tf in time_filters:
            pending_sg = []
            cursor: str | None = None
            seen_cursors: set[str] = set()
            page = 0
            try:
                while page < max(1, int(singstat_max_pages)):
                    page += 1
                    sg_res = sg_adapter.fetch(
                        vintage_id,
                        resource_id="T010001",
                        time_filter=tf,
                        limit=5000,
                        cursor=cursor,
                        hs_prefixes=hs_prefixes,
                    )
                    sg_last_status = sg_res.http_status
                    sg_ref = raw_writer.write(
                        source_id="trade_sg_singstat",
                        vintage=vintage_id,
                        artifact_id=_unique_artifact_id(
                            f"singstat_t010001_{tf.replace(' ', '_')}_p{page}"
                        ),
                        ext="json",
                        payload=sg_res.body,
                        url=sg_res.url,
                        params=sg_res.params,
                        http_status=sg_res.http_status,
                        content_type=sg_res.content_type,
                        retrieved_at=sg_res.retrieved_at,
                        is_synthetic=sg_res.is_synthetic,
                    )
                    raw_artifacts.append(str(sg_ref.data_path))

                    norm_sg = normalize_singstat_records(
                        sg_res.records,
                        vintage_id=vintage_id,
                        raw_artifact_id=sg_ref.metadata.artifact_id,
                        source_url=sg_res.url,
                        retrieval_ts_utc=sg_res.retrieved_at,
                        geo_lookup=geo_lookup,
                    )
                    pending_sg.extend(norm_sg)

                    # A05: use response-level FetchResult pagination metadata (survives filtered empty pages)
                    # and abort if a server repeats a cursor token.
                    next_cursor = sg_res.next_cursor
                    if sg_res.has_more and not next_cursor:
                        raise AdapterFetchError("trade_sg_singstat", "Missing continuation cursor")
                    if not sg_res.has_more:
                        break
                    if next_cursor in seen_cursors:
                        raise AdapterFetchError(
                            "trade_sg_singstat",
                            f"Repeated pagination cursor detected: {next_cursor!r}",
                        )
                    seen_cursors.add(next_cursor)
                    cursor = str(next_cursor)
                else:
                    raise AdapterFetchError("trade_sg_singstat", f"Incomplete pagination for {tf}")

            except (IngestionError, httpx.HTTPError, ValueError) as exc:
                missing_sg.append(tf)
                warnings.append(f"SingStat {tf} incomplete: {exc}")
                sg_last_status = getattr(exc, "status_code", None)
                continue
            if not pending_sg:
                missing_sg.append(tf)
            raw_observations.extend(pending_sg)
            sg_rows_total += len(pending_sg)

        if sg_rows_total:
            source_vintages["trade_sg_singstat"] = vintage_id
        source_outcomes["trade_sg_singstat"] = {
            "status": ("partial" if sg_rows_total else "error") if missing_sg else "ok",
            "http_status": sg_last_status,
            "row_count": sg_rows_total,
            "error": f"{len(missing_sg)} missing SingStat slices" if missing_sg else None,
            "vintage": vintage_id,
        }
    except (IngestionError, httpx.HTTPError, ValueError) as exc:
        status_code = getattr(exc, "status_code", None)
        msg = str(exc)
        warnings.append(f"trade_sg_singstat failed (no synthetic substitution): {msg}")
        source_outcomes["trade_sg_singstat"] = {
            "status": "partial" if sg_rows_total else "error",
            "http_status": status_code,
            "row_count": sg_rows_total,
            "error": msg,
            "vintage": vintage_id,
        }

    # Normalize, derive FX USD values, validate, quarantine, mirror compare.
    normalizer = ObservationNormalizer()
    norm_batch = normalizer.normalize_and_validate(
        raw_observations,
        is_synthetic=False,
        data_label="REAL_PARTIAL",
    )
    normalized_rows = norm_batch.observations
    if norm_batch.invalid_records:
        warnings.append(
            f"{len(norm_batch.invalid_records)} Wave 1 observation(s) failed schema validation."
        )

    derived_builder = DerivedIndicatorBuilder()
    derived_rows = derived_builder.build_derived_rows(normalized_rows, fx_rates)
    derived_by_id = {
        str(r["observation_id"]): r for r in derived_rows if r.get("observation_id")
    }

    thresholds = ValidationThresholds.from_app_config()
    validator = ValidationEngine(thresholds=thresholds)
    val_result = validator.validate_batch(normalized_rows, derived_by_obs_id=derived_by_id)
    severity_counts: dict[str, int] = {}
    for issue in val_result.issues:
        severity_counts[issue.severity] = severity_counts.get(issue.severity, 0) + 1

    quarantine = QuarantineQueue()
    for issue in val_result.issues:
        if issue.severity in {"error", "quarantine"}:
            quarantine.enqueue(issue)
    q_count = len(quarantine.list_entries())

    mirror_engine = MirrorComparisonEngine()
    mirror_rows = mirror_engine.compare(normalized_rows, derived_by_obs_id=derived_by_id)

    backend = DuckDBStorageBackend(":memory:")
    backend.write_table("observations_normalized", normalized_rows)
    backend.write_table("trade_observations_derived", derived_rows)
    backend.write_table("fx_rates", fx_rates)
    backend.write_table("validation_issues", [i.to_dict() for i in val_result.issues])
    backend.write_table("quarantine_queue", quarantine.to_records())
    backend.write_table("mirror_comparisons", mirror_rows)

    obs_periods = sorted({str(r.get("period_key")) for r in normalized_rows if r.get("period_key")})
    reporters = sorted(
        {str(r.get("reporter_code_native")) for r in normalized_rows if r.get("reporter_code_native")}
    )
    coverage_summary = {
        "wave": "wave1_keyless",
        "sources_allowlisted": list(WAVE1_ALLOWLIST),
        "sources_succeeded": sorted(k for k, v in source_outcomes.items() if v.get("status") == "ok"),
        "sources_failed": sorted(k for k, v in source_outcomes.items() if v.get("status") != "ok"),
        "periods": obs_periods,
        "requested_periods": list(sorted_periods),
        "requested_eurostat_reporters": list(eurostat_reporters),
        "missing_eurostat_slices": failed_cells,
        "missing_singstat_filters": missing_sg,
        "latest_period": obs_periods[-1] if obs_periods else None,
        "reporter_count": len(reporters),
        "observation_count": len(normalized_rows),
        "fx_rate_count": len(fx_rates),
        "mirror_pair_count": len(mirror_rows),
        "scope_note": "Partial keyless Wave 1 coverage (EU + SG + ECB non-TWD FX). Not complete global trade totals.",
    }
    validation_summary = {
        "total_issues": len(val_result.issues),
        "severity_counts": severity_counts,
        "quarantined_count": q_count,
        "rejected_normalization_count": len(norm_batch.invalid_records),
    }

    withhold_promotion = (
        not normalized_rows or source_outcomes["trade_eurostat_comext"]["status"] != "ok"
        or bool(norm_batch.invalid_records)
    )
    if promote and withhold_promotion:
        warnings.append("Promotion withheld: missing Eurostat coverage or invalid observations.")
    manifest = snapshot_builder.build_snapshot(
        backend=backend,
        source_vintages=source_vintages,
        coverage_summary=coverage_summary,
        stale_sources=[],
        warnings=warnings,
        data_label="REAL_PARTIAL",
        is_synthetic=False,
        validation_summary=validation_summary,
    )
    snap_id = str(manifest["snapshot_id"])

    backup_path: str | None = None
    promoted = False
    if promote and not withhold_promotion:
        def _pre_promote_backup() -> None:
            nonlocal backup_path
            if auto_backup:
                backup_path = str(backup_manager.create_backup(label="pre_wave1_promote", actor=actor))

        snapshot_builder.promote_last_good(
            snap_id,
            before_promote=_pre_promote_backup,
            actor=actor,
        )
        promoted = True

    any_ok = any(v.get("status") in {"ok", "partial"} for v in source_outcomes.values())
    all_ok = not withhold_promotion and all(v.get("status") == "ok" for v in source_outcomes.values())
    overall_status = "succeeded" if all_ok else ("partial" if any_ok else "failed")

    audit_log.append(
        event_type="wave1_snapshot_built",
        actor=actor,
        entity_id=snap_id,
        payload={
            "status": overall_status,
            "data_label": "REAL_PARTIAL",
            "is_synthetic": False,
            "promoted": promoted,
            "source_outcomes": source_outcomes,
        },
    )

    return Wave1BuildResult(
        status=overall_status,
        snapshot_id=snap_id,
        data_label="REAL_PARTIAL",
        is_synthetic=False,
        promoted=promoted,
        last_good_snapshot_id=snapshot_builder.get_last_good_id(),
        backup_path=backup_path,
        source_outcomes=source_outcomes,
        raw_artifacts=raw_artifacts,
        row_counts=dict(manifest.get("row_counts") or {}),
        warnings=warnings,
        manifest=manifest,
    )
