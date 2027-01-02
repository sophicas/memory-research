"""Localhost-only FastAPI backend for the Global Memory Industry Intelligence System."""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pydantic_core import to_json
import logging
import math
import re
import threading
import uuid
from collections import OrderedDict, defaultdict
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class _BoundedLRUCache:
    """Thread-safe bounded LRU cache backed by OrderedDict."""

    def __init__(self, maxsize: int = 64) -> None:
        self._maxsize = maxsize
        self._data: OrderedDict[Any, Any] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any | None:
        with self._lock:
            if key not in self._data:
                return None
            self._data.move_to_end(key)
            return self._data[key]

    def __setitem__(self, key: Any, value: Any) -> None:
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
            self._data[key] = value
            while len(self._data) > self._maxsize:
                self._data.popitem(last=False)

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field

from memory_intel.api.catalog_reader import CatalogReader
from memory_intel.api.snapshot_reader import SnapshotBundle, SnapshotReader
from memory_intel.audit.log import AuditLog
from memory_intel.mirror.engine import MIRROR_JOIN_KEYS
from memory_intel.orchestration.pipeline import JobRegistry, JobStatus, RefreshOrchestrator
from memory_intel.reporting.exporters import export_csv, export_json, matches_product_group
from memory_intel.reporting.html_briefing import render_html_briefing

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

_JOB_ID_RE = re.compile(r"^job_[a-zA-Z0-9_-]{4,64}$")
_NON_MAPPABLE_ENTITIES = frozenset(
    {
        "WLD",
        "WORLD",
        "TOTAL",
        "AREAS_NES",
        "CONFIDENTIAL",
        "UNKNOWN",
        "0",
        "899",
        "EU",
        "EU27",
        "EU27_2020",
        "EXT_EU",
        "INT_EU",
        "EXT_EU27_2020",
        "INT_EU27_2020",
        "EXT_EA",
        "INT_EA",
        "EXT_EA19",
        "INT_EA19",
        "EXT_EA20",
        "INT_EA20",
        "EXT_EA21",
        "INT_EA21",
        "QP",
        "QS",
        "QV",
        "QW",
        "XC",
        "XL",
    }
)
_LOCALHOST_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]


class _CompressedJSON:
    """Store only compressed bytes. Response headers belong to each request."""

    def __init__(self, body: bytes):
        self.gzip = gzip.compress(body, compresslevel=4, mtime=0)

    @classmethod
    def from_gzip(cls, body: bytes):
        payload = cls.__new__(cls)
        payload.gzip = body
        return payload

    def response(self, request: Request, media_type: str = "application/json") -> Response:
        accepted = request.headers.get("accept-encoding", "").lower()
        headers = {"Vary": "Accept-Encoding"}
        for item in accepted.split(","):
            coding, _, params = item.strip().partition(";")
            if coding.strip() != "gzip":
                continue
            if not params or re.fullmatch(r"\s*q\s*=\s*(?:1(?:\.0*)?|0?\.\d*[1-9]\d*)", params):
                headers["Content-Encoding"] = "gzip"
                return Response(self.gzip, headers=headers, media_type=media_type)
        if "gzip" in accepted:
            # Prevent GZipMiddleware from ignoring an explicit q=0.
            headers["Content-Encoding"] = "identity"
        return Response(gzip.decompress(self.gzip), headers=headers, media_type=media_type)


class RefreshRequest(BaseModel):
    """Payload for ``POST /api/operator/refresh``."""

    synthetic_fixtures: bool = Field(
        default=True,
        description="Must be true while Gate 1 is closed. Live pulls return 403.",
    )
    sources: list[str] | None = Field(
        default=None,
        description="Optional subset of source_ids to refresh.",
    )


def _compute_hhi(values_by_entity: dict[str, float]) -> dict[str, Any]:
    positives = {k: v for k, v in values_by_entity.items() if v is not None and v > 0}
    total = sum(positives.values())
    if total <= 0 or not positives:
        return {
            "hhi": None,
            "top3_share_pct": None,
            "classification": "not_computable",
            "entity_count": 0,
            "total_usd": 0.0,
        }
    shares = sorted((v / total for v in positives.values()), reverse=True)
    hhi = sum((s * 100.0) ** 2 for s in shares)
    top3_share = sum(shares[:3]) * 100.0
    if hhi < 1500:
        classification = "unconcentrated"
    elif hhi <= 2500:
        classification = "moderately_concentrated"
    else:
        classification = "highly_concentrated"
    return {
        "hhi": round(hhi),
        "top3_share_pct": round(top3_share, 1),
        "classification": classification,
        "entity_count": len(positives),
        "total_usd": round(total, 2),
    }


def _directory_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _is_non_mappable(row: dict[str, Any]) -> bool:
    code = str(row.get("partner_code_native") or "").strip().upper()
    entity_id = str(row.get("partner_entity_id") or "").strip().upper()
    name = str(row.get("partner_name_native") or "").strip().lower()
    if code in _NON_MAPPABLE_ENTITIES or entity_id in _NON_MAPPABLE_ENTITIES:
        return True
    if code.startswith(("EXT_", "INT_")) or entity_id.startswith(("EXT_", "INT_")):
        return True
    return name in {"world", "areas, nes", "confidential", "unknown"}


def _entity_iso3_map(geography: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Build lookup mapping native codes / entity_ids to Natural Earth ADM0_A3 metadata."""
    lookup: dict[str, dict[str, Any]] = {}
    for ent in geography.get("entities") or []:
        eid = str(ent.get("entity_id") or "").strip().upper()
        iso2 = str(ent.get("iso2") or "").strip().upper()
        iso3 = ent.get("iso3")
        m49 = ent.get("m49")
        info = {
            "entity_id": eid,
            "name_en": ent.get("name_en", eid),
            "iso3": iso3,
            "mappable": bool(ent.get("mappable", False)),
            "display_zone": ent.get("display_zone", "map" if iso3 else "side_rail"),
            "category": ent.get("category", "country"),
        }
        if eid:
            lookup[eid] = info
        if iso3:
            lookup[str(iso3).strip().upper()] = info
        if iso2 and len(iso2) == 2:
            lookup.setdefault(iso2, info)
        if m49:
            lookup[str(m49).strip()] = info
    return lookup


def _load_geojson_iso2_to_adm0(geojson_path: Path) -> dict[str, dict[str, Any]]:
    """Build fallback ISO-2 -> Natural Earth ADM0_A3 metadata map for partner codes missing from entities.yaml."""
    out: dict[str, dict[str, Any]] = {}
    if not geojson_path.is_file():
        return out
    try:
        gj = json.loads(geojson_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return out
    for feat in gj.get("features") or []:
        props = feat.get("properties") or {}
        adm0 = str(props.get("ADM0_A3") or props.get("ISO_A3_EH") or "").strip().upper()
        if not adm0 or adm0 == "-99":
            continue
        display = str(props.get("NAME_EN") or props.get("NAME") or adm0).strip()
        info = {"entity_id": adm0, "name_en": display, "iso3": adm0, "mappable": True}
        for key in ("ISO_A2_EH", "ISO_A2"):
            code2 = str(props.get(key) or "").strip().upper()
            if code2 and len(code2) == 2 and code2 != "-99" and (key == "ISO_A2" or code2 not in out):
                out[code2] = info
    return out


def _finish_map_coverage(*maps: dict[str, dict[str, Any]]) -> None:
    """Count distinct observed periods after geographical aliases have merged."""
    for countries in maps:
        for entry in countries.values():
            entry["flow_coverage"] = {
                flow: {"first": min(months), "last": max(months), "count": len(months)}
                for flow, months in entry.pop("_periods", {}).items() if months
            }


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


def _positive_mass_kg(quantity: Any, unit: str | None) -> float | None:
    unit = unit.strip().lower() if isinstance(unit, str) else None
    if unit not in ("kg", "100kg") or isinstance(quantity, bool):
        return None
    try:
        kg = float(quantity) * (100 if unit == "100kg" else 1)
    except (TypeError, ValueError, OverflowError):
        return None
    return kg if math.isfinite(kg) and kg > 0 else None


def _product_group_label(row: dict[str, Any]) -> str:
    code = str(row.get("product_code_native") or "")
    hid = str(row.get("harmonised_product_id") or "")
    if code.startswith("852351") or "ssd" in hid.lower():
        return "Solid-state storage (HS 852351)"
    if code.startswith("854232"):
        return "Memory ICs (HS 854232)"
    if hid:
        return hid
    return f"HS {code}" if code else "Unspecified"


def _apply_trade_filters(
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
    frequency: str | None = None,
    classification_revision: str | None = None,
    customs_regime: str | None = None,
    country_group_members: set[str] | None = None,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    search_q = search.strip().lower() if search and search.strip() else None
    rep_q = reporter.strip().lower() if reporter and reporter.strip() else None
    par_q = partner.strip().lower() if partner and partner.strip() else None
    flow_q = flow.strip().lower() if flow and flow.strip() else None
    hs_q = hs_code.strip().lower() if hs_code and hs_code.strip() else None
    src_q = source_id.strip().lower() if source_id and source_id.strip() else None
    val_q = valuation_basis.strip().lower() if valuation_basis and valuation_basis.strip() else None
    st_q = status.strip().lower() if status and status.strip() else None
    freq_q = frequency.strip().lower() if frequency and frequency.strip() else None
    cls_q = (
        classification_revision.strip().lower()
        if classification_revision and classification_revision.strip()
        else None
    )
    regime_q = customs_regime.strip().lower() if customs_regime and customs_regime.strip() else None
    group_upper = {m.upper() for m in country_group_members} if country_group_members else None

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
        if freq_q and str(row.get("frequency") or "").lower() != freq_q:
            continue
        if cls_q:
            cls_val = str(
                row.get("classification_revision") or row.get("hs_version") or ""
            ).lower()
            if cls_val != cls_q:
                continue
        if regime_q:
            reg_val = str(
                row.get("customs_regime") or row.get("trade_system") or ""
            ).lower()
            if reg_val != regime_q:
                continue
        if group_upper is not None:
            row_ids = {
                str(row.get("reporter_entity_id") or "").upper(),
                str(row.get("partner_entity_id") or "").upper(),
                str(row.get("reporter_code_native") or "").upper(),
                str(row.get("partner_code_native") or "").upper(),
            }
            if not (row_ids & group_upper):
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


def _build_briefing_sections(
    bundle: SnapshotBundle,
    rows: list[dict[str, Any]],
    catalog: CatalogReader,
    overview_data: dict[str, Any],
) -> list[dict[str, Any]]:
    kpis = overview_data["kpis"]
    data_label = "SYNTHETIC" if bundle.is_synthetic else bundle.data_label
    qual_sources = catalog.load_qualitative_sources()
    blocked_sources = [s["source_id"] for s in catalog.load_sources() if s.get("status") == "blocked"]
    leads = catalog.load_discovery_leads()
    mirror_flagged = [m for m in bundle.mirror_comparisons if m.get("exceeds_trigger")]

    def lbl(base: str) -> str:
        return f"SYNTHETIC / {base}" if bundle.is_synthetic else base

    return [
        {
            "number": 1,
            "id": "executive_headline",
            "title": "Executive Headline & Decision Summary",
            "label": "SYNTHETIC" if bundle.is_synthetic else "INTERPRETATION",
            "content": (
                f"Active snapshot {bundle.snapshot_id or 'none'} records "
                f"${kpis['total_trade_usd']:,.0f} in valid observed trade flows across "
                f"{kpis['active_reporters']} reporter(s). "
                + (
                    "ALL VALUES ARE SYNTHETIC DEMO FIXTURES — NOT REAL TRADE EVIDENCE."
                    if bundle.is_synthetic
                    else (
                        "LIVE PARTIAL DATA — WAVE 1 keyless coverage only; NOT complete global trade totals. "
                        f"Scope note: {(bundle.manifest.get('coverage_summary') or {}).get('scope_note', 'Partial coverage only.')}"
                        if bundle.data_label.upper() == "REAL_PARTIAL"
                        else "All figures are read-only from the promoted last_good snapshot."
                    )
                )
            ),
            "highlights": [
                f"Exports: ${kpis['export_usd']:,.0f}",
                f"Imports: ${kpis['import_usd']:,.0f}",
                f"Mirror discrepancies >=10%: {len(mirror_flagged)}",
            ],
        },
        {
            "number": 2,
            "id": "scope_snapshot_seal",
            "title": "Scope, Taxonomy & Snapshot Reproducibility Seal",
            "label": lbl("OBSERVED"),
            "content": (
                f"HS 2022 baseline covering memory ICs (HS 854232) with Solid-state storage (HS 852351) strictly separated. "
                f"Snapshot ID: {bundle.snapshot_id or 'N/A'}. Created: {bundle.created_ts or 'N/A'}."
            ),
            "highlights": [
                f"Taxonomy version: {bundle.manifest.get('taxonomy_version', '1.0.0')}",
                f"Geo map version: {bundle.manifest.get('geo_map_version', '1.0.0')}",
                f"Data label: {data_label}",
            ],
        },
        {
            "number": 3,
            "id": "data_coverage_freshness",
            "title": "Data Coverage, Freshness & Stale Diagnostics",
            "label": lbl("OBSERVED"),
            "content": (
                f"Coverage spans {kpis['period_count']} period(s) with "
                f"{kpis['stale_sources_count']} stale source(s) and "
                f"{kpis['quarantine_count']} quarantined item(s)."
            ),
            "highlights": [
                f"Observed rows: {len(rows)}",
                f"Latest period: {kpis['latest_period'] or 'N/A'}",
                "Stale threshold: > 15 days past expected release lag",
            ],
        },
        {
            "number": 4,
            "id": "trade_flows_trend",
            "title": "Global Trade Flows & Monthly Trend",
            "label": lbl("CALCULATED"),
            "content": "Monthly bilateral export and import totals aggregated from valid observed_positive and observed_true_zero rows only.",
            "chart_ref": "monthly_trend",
            "highlights": [
                (
                    f"Net balance (X - M): ${kpis['net_balance_usd']:,.0f}"
                    if kpis.get("net_balance_usd") is not None
                    else f"Net balance (X - M): N/A ({kpis.get('net_balance_reason') or 'not computable'})"
                ),
                "Non-numeric statuses (missing, confidential, blocked, source_error) excluded from sums.",
            ],
        },
        {
            "number": 5,
            "id": "top_reporters_concentration",
            "title": "Top Reporting Economies & Concentration (HHI)",
            "label": lbl("CALCULATED"),
            "content": (
                f"Herfindahl-Hirschman Index (HHI) across reporters is "
                f"{kpis['hhi'] if kpis['hhi'] is not None else 'N/A'} "
                f"({kpis['hhi_classification']}), with Top-3 share at "
                f"{kpis['top3_share_pct'] if kpis['top3_share_pct'] is not None else 'N/A'}%."
            ),
            "chart_ref": "top_reporters",
            "highlights": [
                "EU aggregate is never summed with individual EU member states.",
                "Hong Kong, Macau, Taiwan, and Singapore remain strictly distinct.",
            ],
        },
        {
            "number": 6,
            "id": "bilateral_corridors",
            "title": "Key Bilateral Trade Corridors",
            "label": lbl("OBSERVED"),
            "content": "Leading reporter-to-partner corridors ranked by valid nominal USD value. Non-mappable partner aggregates are isolated in the side rail.",
            "chart_ref": "top_corridors",
            "highlights": [
                f"Active corridors: {len(overview_data['top_corridors'])}",
                f"Non-mappable side-rail entries: {len(overview_data['non_mappable_rail'])}",
            ],
        },
        {
            "number": 7,
            "id": "product_mix_classification",
            "title": "Product Composition & Classification Integrity",
            "label": lbl("OBSERVED"),
            "content": "HS 854232 combines DRAM, NAND/Flash, and other memory ICs at the 6-digit level; national extensions are preserved alongside without silent blending. SSD (852351) stays separate.",
            "highlights": [
                "Pre-2022 series separated as pre-break when present.",
                "Implied unit values are NOT contract ASPs.",
            ],
        },
        {
            "number": 8,
            "id": "unit_values_fx",
            "title": "Implied Unit Values & FX Conversion Audit",
            "label": lbl("CALCULATED"),
            "content": "Unit values are suppressed whenever quantity <= 0, missing, or unit differs (no kg <-> pieces conversion). Missing period-average FX rates are marked incompatible_currency without carry-forward.",
            "highlights": [
                f"FX rate rows in snapshot: {len(bundle.fx_rates)}",
                "Base currency: nominal USD (source USD preferred).",
            ],
        },
        {
            "number": 9,
            "id": "mirror_comparison_audit",
            "title": "Mirror Trade Comparison (FOB vs CIF)",
            "label": lbl("CALCULATED"),
            "content": (
                f"{len(bundle.mirror_comparisons)} strict 8-key mirror comparison(s) evaluated; "
                f"{len(mirror_flagged)} exceed the 10.0% symmetric difference trigger. "
                "No silent reconciliation or FOB/CIF adjustment is applied."
            ),
            "chart_ref": "mirror_gaps",
            "highlights": [
                "Formula: 200 * (A - B) / (|A| + |B|)",
                "Freight/insurance band shown as informational note only.",
            ],
        },
        {
            "number": 10,
            "id": "validation_quarantine",
            "title": "Validation Rules & Quarantine Summary",
            "label": lbl("OBSERVED"),
            "content": (
                f"All 21 validation rules (VR-01..VR-21) executed. "
                f"{len(bundle.validation_issues)} issue(s) recorded and "
                f"{len(bundle.quarantine_queue)} row(s) held in quarantine."
            ),
            "highlights": [
                "Annual-vs-months trigger: >= 5.0% (12 complete months only).",
                "Extreme change triggers: >= 50% MoM / >= 100% YoY on >= $1M.",
            ],
        },
        {
            "number": 11,
            "id": "status_completeness",
            "title": "Non-Numeric States & Missingness Accounting",
            "label": lbl("OBSERVED"),
            "content": "All 17 observation_status states remain distinct. True zeros (observed_true_zero) are never collapsed with missing, unreported, confidential, blocked, or source_error records.",
            "highlights": [
                "Missing observations are NEVER coerced to 0.",
                "Confidential/blocked counts remain visible for audit.",
            ],
        },
        {
            "number": 12,
            "id": "qualitative_evidence_leads",
            "title": "Qualitative Industry Commentary & Leads",
            "label": "INTERPRETATION",
            "content": (
                f"{len(qual_sources)} qualitative sources catalogued in strict isolation from numeric trade totals. "
                f"Blocked sources: {', '.join(blocked_sources) if blocked_sources else 'none'}. "
                f"Unverified discovery leads: {len(leads)} (excluded from production)."
            ),
            "highlights": [
                "Official X API v2 (qual_x_api_v2) remains BLOCKED until paid tier & X_BEARER_TOKEN approved.",
                "Moneyrecipe logged strictly as UNVERIFIED_LEAD.",
            ],
        },
        {
            "number": 13,
            "id": "risks_caveats_limitations",
            "title": "Key Caveats, Rights Constraints & Limitations",
            "label": "ESTIMATED",
            "content": "Source terms vary independently even under personal non-commercial research classification. Re-exports are excluded from headline direct exports by default, and unspecified-regime reporters carry explicit badges.",
            "highlights": [
                "No live API ingestion while Gate 1 remains closed.",
                "ZH-CN UI toggle gated on maintainer-approved glossary.",
            ],
        },
        {
            "number": 14,
            "id": "deferred_modules_next_steps",
            "title": "Deferred Modules & Recommended Next Actions",
            "label": "INTERPRETATION",
            "content": "The Industry page shows separately vintaged cycle, capacity, demand and filing data where available. Spot prices, forecasts and investment opinions remain deferred.",
            "highlights": [
                "Local bookmarks, research notes, and Windows Task Scheduler deferred to V1.1.",
                "Maintainer review required before Gate 1 live pulls.",
            ],
        },
    ]


def create_app(
    *,
    repo_root: Path | None = None,
    data_dir: Path | None = None,
    backups_dir: Path | None = None,
    frontend_dist_dir: Path | None = None,
    local_preview: str | None = None,
) -> FastAPI:
    """Create the configured read-only localhost FastAPI application."""
    root = Path(repo_root) if repo_root else REPO_ROOT
    resolved_data = Path(data_dir) if data_dir else root / "data"
    resolved_backups = Path(backups_dir) if backups_dir else root / "backups"
    resolved_dist = Path(frontend_dist_dir) if frontend_dist_dir else root / "frontend" / "dist"
    geojson_path = root / "assets" / "geo" / "ne_50m_admin_0_countries.geojson"
    geo_iso2_fallback = _load_geojson_iso2_to_adm0(geojson_path)
    globe_path = root / "config/geography/globe.json"
    globe = json.loads(globe_path.read_text(encoding="utf8")) if globe_path.is_file() else {}

    catalog = CatalogReader(root)
    snapshot_reader = SnapshotReader(resolved_data)
    job_registry = JobRegistry(resolved_data / "audit" / "refresh_jobs")
    audit_log = AuditLog(resolved_data / "audit" / "audit_log.jsonl")

    app = FastAPI(
        title="Global Memory Industry Intelligence API",
        version="0.1.0",
        description="Read-only localhost snapshot API (strictly bound to 127.0.0.1:8000).",
    )

    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=4)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_LOCALHOST_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        if local_preview and (
            not request.client or request.client.host not in {"127.0.0.1", "::1"}
            or request.url.hostname not in {"127.0.0.1", "localhost", "::1"}
            or request.headers.get("forwarded") or request.headers.get("x-forwarded-for")
        ):
            return Response(status_code=403)
        response = await call_next(request)
        if local_preview and request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def _compute_overview(
        bundle: SnapshotBundle,
        rows: list[dict[str, Any]],
        *,
        include_reexports: bool = False,
    ) -> dict[str, Any]:
        geo = catalog.load_geography()
        iso_lookup = _entity_iso3_map(geo)

        export_usd = 0.0
        import_usd = 0.0
        total_usd = 0.0
        reporters_val: dict[str, float] = defaultdict(float)
        partners_val: dict[str, float] = defaultdict(float)
        country_map: dict[str, dict[str, Any]] = {}
        non_mappable_rail: list[dict[str, Any]] = []
        monthly_trend: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"period_key": "", "export_usd": 0.0, "import_usd": 0.0, "total_usd": 0.0}
        )
        corridors: dict[tuple[str, str, str], dict[str, Any]] = {}
        status_counts: dict[str, int] = defaultdict(int)
        periods: set[str] = set()

        for row in rows:
            st = str(row.get("quality_status") or "missing")
            status_counts[st] += 1
            period = str(row.get("period_key") or "")
            if period:
                periods.add(period)

            val = _numeric_usd(row)
            flow = str(row.get("flow_code") or "").lower()
            rep_name = str(row.get("reporter_name_native") or row.get("reporter_code_native") or "Unknown")
            rep_code = str(row.get("reporter_code_native") or row.get("reporter_entity_id") or "")
            par_name = str(row.get("partner_name_native") or row.get("partner_code_native") or "Unknown")
            par_code = str(row.get("partner_code_native") or row.get("partner_entity_id") or "")

            if val is not None:
                is_direct = flow in {"export", "import"}
                if is_direct:
                    total_usd += val
                    if flow == "export":
                        export_usd += val
                    else:
                        import_usd += val

                    if period:
                        m = monthly_trend[period]
                        m["period_key"] = period
                        m["total_usd"] += val
                        if flow == "export":
                            m["export_usd"] += val
                        else:
                            m["import_usd"] += val

                if val > 0 and is_direct:
                    reporters_val[rep_name] += val
                    if not _is_non_mappable(row):
                        partners_val[par_name] += val

                    # Map choropleth strictly on ADM0_A3 / ISO_A3_EH (reporter-only to avoid double-counting)
                    rep_info = (
                        iso_lookup.get(str(row.get("reporter_entity_id") or "").upper())
                        or iso_lookup.get(rep_code.upper())
                        or iso_lookup.get(rep_code)
                    )
                    if rep_info and rep_info.get("mappable") and rep_info.get("iso3"):
                        iso3 = str(rep_info["iso3"]).upper()
                        entry = country_map.setdefault(
                            iso3,
                            {
                                "adm0_a3": iso3,
                                "name": rep_info["name_en"],
                                "entity_id": rep_info["entity_id"],
                                "export_usd": 0.0,
                                "import_usd": 0.0,
                                "total_usd": 0.0,
                                "obs_count": 0,
                            },
                        )
                        entry["total_usd"] += val
                        if flow == "export":
                            entry["export_usd"] += val
                        elif flow == "import":
                            entry["import_usd"] += val
                        entry["obs_count"] += 1

                if _is_non_mappable(row):
                    non_mappable_rail.append(
                        {
                            "entity_name": par_name,
                            "entity_code": par_code or str(row.get("partner_entity_id") or ""),
                            "reporter": rep_name,
                            "flow_code": flow,
                            "period_key": period,
                            "value_usd": round(val, 2),
                            "status": st,
                            "reason": "Non-mappable aggregate/confidential bucket — kept out of choropleth polygons.",
                        }
                    )
                else:
                    ckey = (rep_name, par_name, flow)
                    c_entry = corridors.setdefault(
                        ckey,
                        {
                            "reporter": rep_name,
                            "partner": par_name,
                            "flow_code": flow,
                            "value_usd": 0.0,
                            "obs_count": 0,
                            "periods": set(),
                        },
                    )
                    c_entry["value_usd"] += val
                    c_entry["obs_count"] += 1
                    if period:
                        c_entry["periods"].add(period)
            elif _is_non_mappable(row):
                non_mappable_rail.append(
                    {
                        "entity_name": par_name,
                        "entity_code": par_code or str(row.get("partner_entity_id") or ""),
                        "reporter": rep_name,
                        "flow_code": flow,
                        "period_key": period,
                        "value_usd": None,
                        "status": st,
                        "reason": "Non-mappable aggregate/confidential bucket.",
                    }
                )

        from memory_intel.derived.metrics import compute_trade_summary, resolve_disjoint_rows

        cfg_app = catalog.load_app_config() if hasattr(catalog, "load_app_config") else {}
        mirror_threshold = float(
            (cfg_app.get("validation_thresholds") or {}).get("mirror_discrepancy_pct", 10.0)
        )
        shared_summary = compute_trade_summary(
            rows,
            bundle.mirror_comparisons,
            include_reexports=include_reexports,
            mirror_trigger_pct=mirror_threshold,
        )
        disjoint_rows, _exclusions = resolve_disjoint_rows(
            rows, include_reexports=include_reexports
        )
        # Recompute additive totals strictly from disjoint rows (M02).
        total_usd = 0.0
        export_usd = 0.0
        import_usd = 0.0
        reporters_val.clear()
        partners_val.clear()
        partner_map: dict[str, dict[str, Any]] = {}
        country_map.clear()
        monthly_trend.clear()
        corridors.clear()
        non_mappable_rail.clear()
        # Preserve excluded subtotals for inspection without adding them to maps or KPIs.
        excluded_ids = {e["observation_id"] for e in _exclusions
                        if e["reason"] == "eu_partition_overlaps_partner_detail"}
        for row in rows:
            if row.get("observation_id") in excluded_ids:
                non_mappable_rail.append({
                    "entity_name": row.get("partner_name_native"),
                    "entity_code": row.get("partner_code_native"),
                    "reporter": row.get("reporter_code_native"),
                    "flow_code": row.get("flow_code"),
                    "period_key": row.get("period_key"),
                    "value_usd": _numeric_usd(row),
                    "status": row.get("quality_status"),
                    "reason": "EU subtotal excluded to avoid counting bilateral rows twice.",
                })
        def endpoint(row, role, code):
            info = (iso_lookup.get(str(row.get(role + "_entity_id") or "").upper())
                    or iso_lookup.get(code.upper()) or geo_iso2_fallback.get(code.upper()))
            return info.get("iso3") if info and info.get("mappable") else None

        snapshot_flows = []
        for row in disjoint_rows:
            st = str(row.get("quality_status") or "missing")
            period = str(row.get("period_key") or "")
            val = _numeric_usd(row)
            flow = str(row.get("flow_code") or "").lower()
            rep_name = str(row.get("reporter_name_native") or row.get("reporter_code_native") or "Unknown")
            rep_code = str(row.get("reporter_code_native") or row.get("reporter_entity_id") or "")
            par_name = str(row.get("partner_name_native") or row.get("partner_code_native") or "Unknown")
            par_code = str(row.get("partner_code_native") or row.get("partner_entity_id") or "")
            if (val is not None and val >= 0 and period and flow in {"import", "export"}
                    and not _is_non_mappable(row)):
                r, p = endpoint(row, "reporter", rep_code), endpoint(row, "partner", par_code)
                if r and p and r != p:
                    snapshot_flows.append(dict(r=r, p=p, month=period, flow=flow, usd=val,
                                               hs6=str(row.get("product_code_native") or "")[:6]))
            if val is not None:
                is_direct = flow in {"export", "import"}
                if is_direct:
                    total_usd += val
                    if flow == "export":
                        export_usd += val
                    else:
                        import_usd += val
                    if period:
                        m = monthly_trend[period]
                        m["period_key"] = period
                        m["total_usd"] += val
                        if flow == "export":
                            m["export_usd"] += val
                        else:
                            m["import_usd"] += val
                if val > 0 and is_direct:
                    reporters_val[rep_name] += val
                    if not _is_non_mappable(row):
                        partners_val[par_name] += val
                        par_info = (
                            iso_lookup.get(str(row.get("partner_entity_id") or "").upper())
                            or iso_lookup.get(par_code.upper())
                            or geo_iso2_fallback.get(par_code.upper())
                        )
                        if par_info and par_info.get("mappable") and par_info.get("iso3"):
                            p_iso3 = str(par_info["iso3"]).upper()
                            p_entry = partner_map.setdefault(
                                p_iso3,
                                {
                                    "adm0_a3": p_iso3,
                                    "name": par_info["name_en"],
                                    "entity_id": par_info["entity_id"],
                                    "export_usd": 0.0,
                                    "import_usd": 0.0,
                                    "total_usd": 0.0,
                                    "obs_count": 0,
                                },
                            )
                            if period and is_direct:
                                p_entry.setdefault("_periods", {}).setdefault(flow, set()).add(period)
                            p_entry["total_usd"] += val
                            if flow == "export":
                                p_entry["export_usd"] += val
                            elif flow == "import":
                                p_entry["import_usd"] += val
                            p_entry["obs_count"] += 1
                    rep_info = (
                        iso_lookup.get(str(row.get("reporter_entity_id") or "").upper())
                        or iso_lookup.get(rep_code.upper())
                        or iso_lookup.get(rep_code)
                    )
                    if rep_info and rep_info.get("mappable") and rep_info.get("iso3"):
                        iso3 = str(rep_info["iso3"]).upper()
                        entry = country_map.setdefault(
                            iso3,
                            {
                                "adm0_a3": iso3,
                                "name": rep_info["name_en"],
                                "entity_id": rep_info["entity_id"],
                                "export_usd": 0.0,
                                "import_usd": 0.0,
                                "total_usd": 0.0,
                                "obs_count": 0,
                            },
                        )
                        if period and is_direct:
                            entry.setdefault("_periods", {}).setdefault(flow, set()).add(period)
                        entry["total_usd"] += val
                        if flow == "export":
                            entry["export_usd"] += val
                        elif flow == "import":
                            entry["import_usd"] += val
                        entry["obs_count"] += 1
                if _is_non_mappable(row):
                    non_mappable_rail.append(
                        {
                            "entity_name": par_name,
                            "entity_code": par_code or str(row.get("partner_entity_id") or ""),
                            "reporter": rep_name,
                            "flow_code": flow,
                            "period_key": period,
                            "value_usd": round(val, 2),
                            "status": st,
                            "reason": "Non-mappable aggregate/confidential bucket — kept out of choropleth polygons.",
                        }
                    )
                else:
                    ckey = (rep_name, par_name, flow)
                    c_entry = corridors.setdefault(
                        ckey,
                        {
                            "reporter": rep_name,
                            "partner": par_name,
                            "flow_code": flow,
                            "value_usd": 0.0,
                            "obs_count": 0,
                            "periods": set(),
                        },
                    )
                    c_entry["value_usd"] += val
                    c_entry["obs_count"] += 1
                    if period:
                        c_entry["periods"].add(period)
                        monthly = c_entry.setdefault("monthly", defaultdict(float))
                        monthly[period] += val
                        by_product = c_entry.setdefault("products", defaultdict(float))
                        by_product[str(row.get("product_code_native"))[:6]] += val
            elif _is_non_mappable(row):
                non_mappable_rail.append(
                    {
                        "entity_name": par_name,
                        "entity_code": par_code or str(row.get("partner_entity_id") or ""),
                        "reporter": rep_name,
                        "flow_code": flow,
                        "period_key": period,
                        "value_usd": None,
                        "status": st,
                        "reason": "Non-mappable aggregate/confidential bucket.",
                    }
                )

        _finish_map_coverage(country_map, partner_map)
        top_reporters = [
            {"name": k, "value_usd": round(v, 2)}
            for k, v in sorted(reporters_val.items(), key=lambda item: item[1], reverse=True)[:10]
        ]
        top_partners = [
            {"name": k, "value_usd": round(v, 2)}
            for k, v in sorted(partners_val.items(), key=lambda item: item[1], reverse=True)[:10]
        ]
        from memory_intel.api.route_metrics import globe_payload, snapshot_leaders, summarize_routes
        details = summarize_routes(corridors, sorted(monthly_trend))
        top_corridors = [
            {
                "reporter": c["reporter"],
                "partner": c["partner"],
                "flow_code": c["flow_code"],
                "value_usd": round(c["value_usd"], 2),
                "obs_count": c["obs_count"],
                "periods": sorted(c["periods"]),
                "details": details[(c["reporter"],c["partner"],c["flow_code"])],
            }
            for c in sorted(corridors.values(), key=lambda x: x["value_usd"], reverse=True)
        ]

        _PRODUCT_LABELS = {
            "854232": "Memory ICs, all types",
            "852351": "Solid-state storage including SSDs",
            "847330": "Computer parts incl. DIMMs (broad proxy)",
        }
        prod_agg: dict[str, dict[str, Any]] = {}
        for row in disjoint_rows:
            val = _numeric_usd(row)
            flow = str(row.get("flow_code") or "").lower()
            if val is None or flow not in {"export", "import"}:
                continue
            code = str(row.get("product_code_native") or "").strip()
            hs6 = code[:6] if len(code) >= 6 else (code or "other")
            p_entry = prod_agg.setdefault(
                hs6,
                {
                    "hs6": hs6,
                    "label": _PRODUCT_LABELS.get(hs6, f"HS {hs6}"),
                    "export_usd": 0.0,
                    "import_usd": 0.0,
                    "total_usd": 0.0,
                    "obs_count": 0,
                },
            )
            p_entry["total_usd"] += val
            if flow == "export":
                p_entry["export_usd"] += val
            elif flow == "import":
                p_entry["import_usd"] += val
            p_entry["obs_count"] += 1
        _PRODUCT_SCOPES = {
            "854232": "core_memory",
            "852351": "adjacent_storage",
            "847330": "broad_proxy",
        }
        prod_grand_total = sum(p["total_usd"] for p in prod_agg.values()) or 1.0
        core_memory_usd = sum(p["total_usd"] for k, p in prod_agg.items() if _PRODUCT_SCOPES.get(k) == "core_memory")
        adjacent_storage_usd = sum(p["total_usd"] for k, p in prod_agg.items() if _PRODUCT_SCOPES.get(k) == "adjacent_storage")
        broad_proxy_usd = sum(p["total_usd"] for k, p in prod_agg.items() if _PRODUCT_SCOPES.get(k) == "broad_proxy")
        selected_basket_usd = sum(p["total_usd"] for p in prod_agg.values())
        share_denom_label = "selected_hs6_basket" if len(prod_agg) > 1 else "single_hs6"
        product_scope_summary = {
            "core_memory_usd": round(core_memory_usd, 2),
            "adjacent_storage_usd": round(adjacent_storage_usd, 2),
            "broad_proxy_usd": round(broad_proxy_usd, 2),
            "core_plus_storage_usd": round(core_memory_usd + adjacent_storage_usd, 2),
            "selected_basket_usd": round(selected_basket_usd, 2),
            "mixes_broad_proxy": bool(broad_proxy_usd > 0 and (core_memory_usd > 0 or adjacent_storage_usd > 0)),
            "mixes_adjacent_storage": bool(adjacent_storage_usd > 0 and core_memory_usd > 0),
            "share_denominator": share_denom_label,
        }
        product_breakdown = [
            {
                "hs6": p["hs6"],
                "label": p["label"],
                "product_scope": _PRODUCT_SCOPES.get(p["hs6"], "other"),
                "is_core_memory": p["hs6"] == "854232",
                "export_usd": round(p["export_usd"], 2),
                "import_usd": round(p["import_usd"], 2),
                "total_usd": round(p["total_usd"], 2),
                "obs_count": p["obs_count"],
                "share_pct": round(100.0 * p["total_usd"] / prod_grand_total, 1),
                "basket_share_pct": round(100.0 * p["total_usd"] / prod_grand_total, 1),
                "share_denominator": share_denom_label,
            }
            for p in sorted(prod_agg.values(), key=lambda x: x["total_usd"], reverse=True)
        ]
        hhi_info = shared_summary["exporter_hhi"]
        mirror_counts = shared_summary["mirror"]
        cov = shared_summary["coverage"]
        deferred = catalog.load_deferred_modules()
        sorted_periods = sorted(periods)

        return {
            "snapshot_meta": bundle.banner_meta(),
            "kpis": {
                "total_trade_usd": shared_summary["gross_reported_both_sides_usd"],
                "gross_total_label": shared_summary["gross_total_label"],
                "export_usd": shared_summary["export_usd"] if shared_summary["export_usd"] is not None else 0.0,
                "import_usd": shared_summary["import_usd"] if shared_summary["import_usd"] is not None else 0.0,
                "net_balance_usd": shared_summary["net_balance_usd"],
                "net_balance_reason": shared_summary["net_balance_reason"],
                "active_reporters": len(reporters_val),
                "period_count": len(sorted_periods),
                "latest_period": sorted_periods[-1] if sorted_periods else None,
                "observation_count": len(rows),
                "observed_status_count": cov["observed_status_count"],
                "observed_status_pct": cov["observed_status_pct"],
                "usd_coverage_count": cov["usd_coverage_count"],
                "usd_coverage_pct": cov["usd_coverage_pct"],
                "hhi": hhi_info["hhi_rounded"],
                "hhi_population": "exporter_reporters_disjoint",
                "hhi_entity_count": hhi_info["entity_count"],
                "hhi_classification": (
                    "highly_concentrated"
                    if (hhi_info["hhi_rounded"] or 0) >= 2500
                    else "moderately_concentrated"
                    if (hhi_info["hhi_rounded"] or 0) >= 1500
                    else "unconcentrated"
                    if hhi_info["hhi_rounded"] is not None
                    else "unavailable"
                ),
                "top3_share_pct": None,
                "mirror_pairs_count": mirror_counts["valid_pair_count"],
                "mirror_valid_count": mirror_counts["valid_pair_count"],
                "mirror_incompatible_count": mirror_counts["incompatible_count"],
                "mirror_unmatched_count": mirror_counts["unmatched_count"],
                "mirror_eligible_trigger_count": mirror_counts["eligible_trigger_count"],
                "mirror_triggers_count": mirror_counts["triggers_count"],
                "mirror_trigger_threshold_pct": mirror_counts["trigger_threshold_pct"],
                "validation_issues_count": len(bundle.validation_issues),
                "quarantine_count": len(bundle.quarantine_queue),
                "stale_sources_count": len(bundle.manifest.get("stale_sources") or []),
            },
            "monthly_trend": [
                {
                    "period_key": v["period_key"],
                    "export_usd": round(v["export_usd"], 2),
                    "import_usd": round(v["import_usd"], 2),
                    "total_usd": round(v["total_usd"], 2),
                }
                for v in sorted(monthly_trend.values(), key=lambda x: x["period_key"])
            ],
            "top_reporters": top_reporters,
            "top_partners": top_partners,
            "top_corridors": top_corridors[:120],
            "all_corridors": top_corridors,
            **globe_payload(snapshot_leaders(snapshot_flows, all_pairs=True)),
            "product_breakdown": product_breakdown,
            "product_scope_summary": product_scope_summary,
            "country_map_values": sorted(
                country_map.values(), key=lambda x: x["total_usd"], reverse=True
            ),
            "partner_map_values": sorted(
                partner_map.values(), key=lambda x: x["total_usd"], reverse=True
            ),
            "map_join_spec": {
                "primary_key": "ADM0_A3",
                "fallback_key": "ISO_A3_EH",
                "forbidden_key": "ISO_A2",
            },
            "non_mappable_rail": non_mappable_rail,
            "status_counts": dict(status_counts),
            "alerts": [
                {
                    "rule_id": issue.get("rule_id"),
                    "severity": issue.get("severity"),
                    "message": issue.get("message"),
                    "source_id": issue.get("source_id"),
                }
                for issue in bundle.validation_issues[:10]
            ],
            "deferred_modules": deferred["deferred_modules"],
        }

    # ------------------------------------------------------------------
    # API Routes
    # ------------------------------------------------------------------

    @app.get("/api/history")
    def history(reporter: str = Query("NL",pattern="^[A-Z]{2}$"),
                hs6: str = Query("854232",pattern="^[0-9]{6}$"),
                flow: str = Query("import",pattern="^(export|import)$"),
                partner: str = Query("",pattern="^[A-Z0-9_]{0,16}$")) -> dict[str, Any]:
        from memory_intel.orchestration.history import query_history
        return query_history(resolved_data, reporter, hs6, flow, partner)

    # Direction is independent of the customs authority that supplied the value.
    origin_sql = "IF(flow='export', reporter, partner)"
    destination_sql = "IF(flow='export', partner, reporter)"

    @app.get("/api/history/pair")
    def pair_history(country: str = Query(pattern="^[A-Z]{2}$"),
                     hs6: str = Query(pattern="^[0-9]{6}$"),
                     flow: str = Query(pattern="^(export|import)$"),
                     partner: str = Query("", pattern="^[A-Z]{0,2}$")):
        root = resolved_data / "history"
        pointer = root / "active.txt"
        version = pointer.read_text(encoding="ascii").strip() if pointer.is_file() else ""
        files = sorted(map(str, (root / version).glob("panel_*.parquet"))) if re.fullmatch(
            r"v[0-9]{8}_[0-9]{6}", version) else []
        files += national_files + subscription_files
        if not files:
            return dict(series=[], partners=[], sources=[], countries=[], zero_conflicts=[])
        focus, other = (origin_sql, destination_sql) if flow == "export" else (destination_sql, origin_sql)
        with history_panel.cursor(files, "routes") as db:
            countries = db.execute("""
                SELECT reporter FROM panel WHERE hs6=?
                UNION SELECT partner FROM panel WHERE hs6=? ORDER BY 1
            """, [hs6, hs6]).fetchall()
            db.execute(f"""CREATE TEMP TABLE pair_scope AS
                SELECT month, {other} AS counterpart, usd, source_id, valuation, flow
                FROM panel WHERE hs6=? AND {focus}=? AND usd IS NOT NULL""", [hs6, country])
            series = db.execute("""
                SELECT month, round(sum(usd),2) FROM pair_scope
                WHERE ?='' OR counterpart=? GROUP BY month ORDER BY month
            """, [partner, partner]).fetchall()
            partners = db.execute("""
                SELECT counterpart, round(sum(usd),2), NULL FROM pair_scope
                WHERE month=(SELECT max(month) FROM pair_scope)
                GROUP BY counterpart ORDER BY 2 DESC, 1
            """).fetchall()
            sources = db.execute("""
                SELECT DISTINCT source_id, valuation, flow FROM pair_scope
                WHERE ?='' OR counterpart=? ORDER BY ALL
            """, [partner, partner]).fetchall()
            conflicts = []
            if partner and country != partner:
                from memory_intel.api.route_metrics import corridor_detail

                src, dst = (country, partner) if flow == "export" else (partner, country)
                reports = corridor_detail(db, "hs6=?", [hs6], [src], [dst], src, dst)
                conflicts = [row for row in reports if row["origin"] == src and row["zero_side"]]
        return dict(series=series, partners=partners, sources=sources, countries=[r[0] for r in countries],
                    zero_conflicts=conflicts)

    mix_lock = threading.Lock()

    @app.get("/api/industry/mix")
    def industry_mix(request: Request) -> Response:
        pointer = resolved_data / "cn8" / "active.txt"
        vintage = pointer.read_text(encoding="ascii").strip() if pointer.is_file() else ""
        history = resolved_data / "history" / "active.txt"
        version = history.read_text(encoding="ascii").strip() if history.is_file() else ""
        # Serialize cold reads so simultaneous visitors share one DuckDB scan.
        with mix_lock:
            payload = cached_mix(pointer, vintage, history, version, national)
        return payload.response(request)

    @lru_cache(maxsize=1)
    def cached_mix(pointer: Path, vintage: str, history: Path, version: str,
                   national: Path | None) -> _CompressedJSON:
        import duckdb
        from memory_intel.orchestration.national import detail_label
        from memory_intel.orchestration.history import CN8_LABELS
        result = []
        with duckdb.connect(config={"threads":2,"memory_limit":"512MB"}) as db:
            for folder, glob, col, source in (
                (pointer.parent / vintage if re.fullmatch(r"v[0-9]{8}_[0-9]{6}_cn", vintage) else None,
                 "panel_????-??.parquet", "cn8", "'trade_eurostat_comext'"),
                (national, "detail_*.parquet", "label", "source_id")):
                files = [str(f) for f in folder.glob(glob)] if folder else []
                if not files:
                    continue
                where = "WHERE starts_with(native_code, '854232')" if folder == national else ""
                native = "native_code" if folder == national else "cn8"
                rows = db.execute(f"""
                    SELECT month, flow, {source}, {col}, {native}, sum(usd)
                    FROM read_parquet(?, union_by_name=true) {where} GROUP BY ALL ORDER BY month
                """, [files]).fetchall()
                result.extend(dict(month=m, flow=f, source=s, native_code=code,
                                   label=detail_label(s, f, code, CN8_LABELS.get(k, k), m), usd=v)
                              for m,f,s,k,code,v in rows if v is not None)
            proxies = []
            equipment = (sorted(map(str, (history.parent / version).glob("panel_proxy_????-??.parquet")))
                         if re.fullmatch(r"v[0-9]{8}_[0-9]{6}", version) else [])
            files = national_files + subscription_files + equipment
            if files:
                # Keep each reporter and source separate. Never total overlapping proxies.
                proxies = [dict(reporter=r, source=s, code=c, month=m, usd=u)
                           for r,s,c,m,u in db.execute("""
                    SELECT reporter, source_id, hs6, month, sum(usd)
                    FROM read_parquet(?, union_by_name=true)
                    WHERE hs6 IN ('848620','848690','847150','847180') AND flow='export'
                    GROUP BY ALL ORDER BY month
                """, [files]).fetchall()]
        result_body = {"rows": result, "proxies": proxies, "provisional_jp_imports": jp_provisional,
                "proxy_history_vintage": version if equipment else None,
                "cn8_vintage": vintage if any(r["source"]=="trade_eurostat_comext" for r in result) else None,
                "national_vintage": national.name if national else None}
        return _CompressedJSON(to_json(result_body))

    @app.get("/api/context")
    def context_data() -> dict[str, Any]:
        import json
        folder = resolved_data / "context"
        pointer = folder / "active.txt"
        payload: dict[str, Any] = {"series": [], "financials": [], "policy": [], "unavailable": []}
        if pointer.is_file():
            key = pointer.read_text(encoding="ascii").strip()
            if re.fullmatch(r"v[0-9]{8}_[0-9]{6}", key):
                payload = json.loads((folder / (key + ".json")).read_text(encoding="utf8"))
        # New domain panels remain separate from the context pull and are joined only at read time.
        # This keeps provenance and key-required coverage visible without fabricating missing rows.
        context_financials = list(payload.get("financials") or [])
        context_policy = list(payload.get("policy") or [])
        try:
            from memory_intel.orchestration.disclosures import issuer_coverage, load_disclosures, merge_financials
            disclosures = load_disclosures(resolved_data)
            merged_fin = merge_financials(context_financials, disclosures.get("records") or [])
            payload["financials"] = merged_fin
            present_sources = {str(r.get("source") or "") for r in merged_fin}
            payload["disclosure_coverage"] = issuer_coverage(disclosures.get("coverage") or [], context_financials)
            payload["disclosure_vintage"] = disclosures.get("vintage")
            payload["unavailable"] = payload.get("unavailable", []) + [
                {"source": row.get("source", ""), "reason": row.get("reason", "")}
                for row in payload["disclosure_coverage"]
                if row.get("status") not in ("reported",)
                and str(row.get("source") or "") not in present_sources
            ]
        except Exception as exc:
            logger.warning("Failed to load disclosures in /api/context: %s", exc, exc_info=True)
            payload["unavailable"] = payload.get("unavailable", []) + [
                {
                    "source": "disclosures",
                    "reason": f"Failed to load disclosures: {exc.__class__.__name__}: {exc}",
                }
            ]
        from memory_intel.financial_fx import apply_financial_fx
        apply_financial_fx(payload, resolved_data / "financial_fx.json")
        try:
            from memory_intel.orchestration.policy import load_policy
            policy = load_policy(resolved_data)
            merged_pol: list[dict[str, Any]] = []
            seen_links: set[str] = set()
            for ev in list(policy.get("policy") or []) + context_policy:
                lnk = str(ev.get("link") or "")
                if lnk and lnk not in seen_links:
                    seen_links.add(lnk)
                    merged_pol.append(ev)
            merged_pol.sort(key=lambda e: str(e.get("date") or ""), reverse=True)
            payload["policy"] = merged_pol
            payload["policy_vintage"] = policy.get("vintage")
            payload["unavailable"] = payload.get("unavailable", []) + policy.get("unavailable", [])
        except Exception as exc:
            logger.warning("Failed to load policy events in /api/context: %s", exc, exc_info=True)
            payload["unavailable"] = payload.get("unavailable", []) + [
                {
                    "source": "policy",
                    "reason": f"Failed to load policy events: {exc.__class__.__name__}: {exc}",
                }
            ]
        payload["qualitative_sources"] = [
            {
                "source_id": "qual_sia",
                "publisher": "Semiconductor Industry Association (SIA)",
                "url": "https://www.semiconductors.org/category/press-releases/",
                "tag": "INTERPRETATION",
                "access": "manual citation only",
            },
            {
                "source_id": "qual_wsts",
                "publisher": "World Semiconductor Trade Statistics (WSTS)",
                "url": "https://www.wsts.org/PRESS",
                "tag": "INTERPRETATION",
                "access": "manual citation only",
            },
        ]
        return payload

    @app.get("/api/health")
    def api_health(request: Request) -> dict[str, Any]:
        app_cfg = catalog.load_app_config()
        gate = app_cfg.get("gate_status") or {}
        server = app_cfg.get("server") or {}
        configured = f"{server.get('host', DEFAULT_HOST)}:{server.get('port', DEFAULT_PORT)}"
        # Use ASGI's server socket rather than the untrusted Host header.
        socket = request.scope.get("server")
        runtime = None
        if socket and socket[1] is not None:
            host, port = socket
            runtime = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
        meta = snapshot_reader.load_banner_meta()
        from memory_intel.core.readiness import check_frontend_bundle

        bundle_check = check_frontend_bundle(resolved_dist)
        return {
            "status": "ok",
            "snapshot_id": meta["snapshot_id"],
            "data_label": meta["data_label"],
            "is_synthetic": meta["is_synthetic"],
            "created_ts": meta["created_ts"],
            "banner_text": meta["banner_text"],
            "stale_sources": meta["stale_sources"],
            "warnings": meta["warnings"],
            "source_vintages": meta["source_vintages"],
            "coverage_summary": meta["coverage_summary"],
            "validation_summary": meta["validation_summary"],
            "gate_1_approved": bool(gate.get("gate_1_approved", False)),
            "live_ingestion_enabled": bool(gate.get("live_ingestion_enabled", False)),
            "server_bind": runtime or configured,
            "configured_server_bind": configured,
            "runtime_server_bind": runtime,
            "frontend_built": bundle_check["ready"],
            "frontend_readiness": bundle_check,
        }

    _overview_cache = _BoundedLRUCache(maxsize=64)

    @app.get("/api/overview")
    def api_overview(
        hs6: str = Query(default="", pattern="^(854232|852351|847330|848620|848690|847150|847180|core)?$"),
        period: str = Query(default="", pattern=r"^(\d{4}-\d{2})?$"),
    ) -> dict[str, Any]:
        from dataclasses import replace

        from memory_intel.derived.metrics import resolve_disjoint_rows

        bundle = snapshot_reader.load_active()
        cache_key = (bundle.snapshot_id, hs6, period)
        cached = _overview_cache.get(cache_key)
        if cached is not None:
            return cached

        all_rows = snapshot_reader.merged_observations(bundle)
        available_periods = sorted(
            {str(r.get("period_key")).strip() for r in all_rows if r.get("period_key")}
        )
        rows = all_rows
        if hs6:
            codes = ("854232", "852351") if hs6 == "core" else (hs6,)
            rows = [r for r in rows if str(r.get("product_code_native")).startswith(codes)]
        if period:
            rows = [r for r in rows if str(r.get("period_key") or "").strip() == period]
        if hs6 or period:
            ids = {r["observation_id"] for r in rows}
            bundle = replace(bundle,
                mirror_comparisons=[p for p in bundle.mirror_comparisons
                    if all(not p.get(k) or p[k] in ids for k in ("reporter_obs_id", "partner_obs_id"))],
                validation_issues=[i for i in bundle.validation_issues if i.get("observation_id") in ids],
                quarantine_queue=[i for i in bundle.quarantine_queue if i.get("observation_id") in ids])
        result = _compute_overview(bundle, rows)
        result["available_periods"] = available_periods
        result["selected_period"] = period
        mass = defaultdict(lambda: [0.0, 0.0])
        for r in resolve_disjoint_rows(rows)[0]:
            kg = _positive_mass_kg(r.get("quantity_1"), r.get("quantity_1_unit"))
            usd = _numeric_usd(r)
            if (_is_non_mappable(r) or not r.get("unit_value_valid") or usd is None
                    or r.get("kg_estimated") or not math.isfinite(usd) or usd < 0 or kg is None):
                continue
            key = (str(r["product_code_native"])[:6], r["flow_code"], r["period_key"])
            mass[key][0] += usd
            mass[key][1] += kg
        result["mass_values"] = [dict(hs6=code, flow=flow, period=period_k, usd_per_kg=round(usd/kg, 2))
            for (code, flow, period_k), (usd, kg) in sorted(mass.items())
            if math.isfinite(kg) and math.isfinite(usd / kg)]
        _overview_cache[cache_key] = result
        return result

    from memory_intel.orchestration.history_panel import HistoryPanel

    from memory_intel.orchestration.national import active_national
    from memory_intel.orchestration.jp_trade import provisional_imports
    national = active_national(resolved_data)
    jp_provisional = provisional_imports(national)
    national_files = sorted(str(p) for p in national.glob("panel_*.parquet")) if national else []
    subscription_files = []
    preview_rows = None
    preview_months = {}
    if local_preview:
        import os
        from memory_intel.orchestration.local_preview import read_preview

        if os.getenv("K_SERVICE"):
            raise ValueError("Research previews are unavailable on Cloud Run")
        from memory_intel.orchestration.local_preview import subscription_panel
        subscription = subscription_panel(resolved_data, local_preview)
        if subscription:
            panel_file, preview_months = subscription
            subscription_files.append(str(panel_file))
        else:
            preview_rows, preview_months = read_preview(resolved_data, local_preview)
    history_panel = HistoryPanel(preview_rows, prepared=None if local_preview else resolved_data / "history/prepared")
    _overview_history_cache = _BoundedLRUCache(maxsize=16)

    from memory_intel.api.coverage import register_coverage
    register_coverage(app, root, resolved_data, history_panel, national, national_files, subscription_files)

    @app.get("/api/overview/history", response_model=dict[str, Any])
    def api_overview_history(
        request: Request,
        corridor: str = Query("", pattern="^([A-Z]{3}-[A-Z]{3})?$"),
        compact: bool = False,
        leaders_only: bool = False,
        counting: str = Query("routes", pattern="^(routes|declarations)$"),
        hs6: str = Query(default="", pattern="^(854232|852351|847330|848620|848690|847150|847180|core)?$"),
        date_from: str = Query(default="", pattern=r"^(\d{4}-\d{2})?$"),
        date_to: str = Query(default="", pattern=r"^(\d{4}-\d{2})?$"),
    ) -> Response | dict[str, Any]:

        hist_dir = resolved_data / "history"
        pointer = hist_dir / "active.txt"
        if not pointer.is_file():
            if snapshot_reader.load_banner_meta()["is_synthetic"] and not corridor:
                demo = snapshot_reader.load_active()
                rows = snapshot_reader.merged_observations(demo)
                periods = sorted({r["period_key"] for r in rows if r.get("period_key")})
                codes = ("854232", "852351") if hs6 == "core" else (hs6,)
                selected = [r for r in rows if str(r.get("product_code_native")).startswith(codes)
                            and (not date_from or (r.get("period_key") or "") >= date_from)
                            and (not date_to or (r.get("period_key") or "") <= date_to)]
                return {**_compute_overview(demo, selected), "available_periods": periods}
            raise HTTPException(status_code=404, detail="No active history panel found.")
        vintage = pointer.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", vintage):
            raise HTTPException(status_code=404, detail="Invalid active history pointer.")
        panel_dir = hist_dir / vintage

        cn8_pointer = resolved_data / "cn8" / "active.txt"
        cn8_vintage = cn8_pointer.read_text(encoding="ascii").strip() if hs6 in ("", "core", "854232") and cn8_pointer.is_file() else ""
        cache_key = (vintage, counting, cn8_vintage, hs6, date_from, date_to, compact, leaders_only, corridor)
        cached = _overview_history_cache.get(cache_key)
        if cached is not None:
            return cached.response(request)

        if (not local_preview and compact and leaders_only and counting == "routes"
                and not any((hs6, corridor, date_from, date_to))):
            from memory_intel.api.prepared_overview import read_overview
            prepared = read_overview(root, resolved_data)
            if prepared is not None:
                payload = _CompressedJSON.from_gzip(prepared)
                _overview_history_cache[cache_key] = payload
                return payload.response(request)

        files = sorted(str(p) for p in panel_dir.glob("panel_*.parquet")) + national_files + subscription_files
        if not files:
            raise HTTPException(status_code=404, detail="No history parquet files found.")

        geo = catalog.load_geography()
        entities = geo.get("entities") or []
        bmap = geo.get("boundary_map") or []
        adm0_by_ent: dict[str, str] = {}
        for bm in bmap:
            eid = str(bm.get("entity_id") or "").upper()
            adm0 = str(bm.get("adm0_a3") or bm.get("iso_a3_eh") or "").upper()
            if eid and adm0 and adm0 != "-99":
                adm0_by_ent[eid] = adm0

        iso2_map: dict[str, tuple[str, str, str, bool]] = {}
        # A territory can share a fallback ISO_A2_EH with a sovereign country.
        # Always prefer the primary ISO_A2 (e.g. AU belongs to AUS, not ATC).
        for a2, info in geo_iso2_fallback.items():
            adm0 = info["iso3"]
            iso2_map[a2] = (adm0, adm0, info["name_en"], True)
        for ent in entities:
            iso2 = str(ent.get("iso2") or "").upper()
            eid = str(ent.get("entity_id") or "").upper()
            iso3 = str(ent.get("iso3") or "").upper()
            adm0 = adm0_by_ent.get(eid) or (iso3 if len(iso3) == 3 else eid if len(eid) == 3 else "")
            name = str(ent.get("name_en") or eid or iso2)
            mappable = bool(ent.get("mappable")) and bool(adm0) and len(adm0) == 3
            if iso2:
                iso2_map[iso2] = (eid or adm0, adm0, name, mappable)
        # Ensure Eurostat ISO-2 quirks map cleanly
        if "GR" not in iso2_map and "EL" in iso2_map:
            iso2_map["GR"] = iso2_map["EL"]
        if "GB" not in iso2_map and "UK" in iso2_map:
            iso2_map["GB"] = iso2_map["UK"]
        for alias, canonical in (("EL", "GR"), ("UK", "GB"), ("XS", "RS")):
            if canonical in iso2_map:
                iso2_map[alias] = iso2_map[canonical]
        # Keep point-only territories independent of their sovereign state.
        for code, (iso2, _, _, name, _) in globe.get("points", {}).items():
            iso2_map[iso2] = (code, code, name, True)
        iso2_map.setdefault("XK", ("XKX", "XKX", "Kosovo", True))
        iso2_map.setdefault("QA", ("QAT", "QAT", "Qatar", True))
        # Explicitly exclude special aggregate codes
        for bad in ("EU", "EA", "QR", "QV", "QU", "QQ", "XC", "XL", "XW", "ZZ", "WW"):
            iso2_map.pop(bad, None)

        def _resolve_iso2(code: str) -> tuple[str, str, str, bool]:
            c = str(code or "").strip().upper()
            if c in ("EL", "GR"):
                c = "GR"
            if c in ("UK", "GB"):
                c = "GB"
            if c in iso2_map:
                return iso2_map[c]
            return (c, "", c, False)

        con = history_panel.cursor(files, counting)
        try:
            avail_rows = con.execute(
                "SELECT DISTINCT month FROM panel ORDER BY month"
            ).fetchall()
            available_periods = [str(r[0]) for r in avail_rows if r[0]]

            clauses: list[str] = ["usd IS NOT NULL"]
            params: list[Any] = []
            if hs6 == "core":
                clauses.append("hs6 IN ('854232', '852351')")
            elif hs6:
                clauses.append("hs6 = ?")
                params.append(hs6)
            else:
                clauses.append("hs6 IN ('854232','852351','847330')")
            product_sql, product_params = " AND ".join(clauses), params.copy()
            if date_from:
                clauses.append("month >= ?")
                params.append(date_from)
            if date_to:
                clauses.append("month <= ?")
                params.append(date_to)
            where_sql = " AND ".join(clauses)

            if corridor:
                from memory_intel.api.route_metrics import (corridor_calendar, corridor_coverage, corridor_detail,
                                                            previous_corridor_window, corridor_memory_detail)

                origin, destination = (globe.get("aliases", {}).get(code, code)
                                       for code in corridor.split("-"))
                def aliases(code):
                    return sorted(k for k in iso2_map if _resolve_iso2(k)[1] == code and _resolve_iso2(k)[3])

                a, b = aliases(origin), aliases(destination)
                if not a or not b or origin == destination:
                    raise HTTPException(status_code=404, detail="Unknown corridor")
                try:
                    calendar = corridor_calendar(
                        date_from or available_periods[0], date_to or available_periods[-1]
                    ) if available_periods else []
                except ValueError as exc:
                    raise HTTPException(422, "Invalid calendar month") from exc
                rows = corridor_detail(con, where_sql, params, a, b, origin, destination)
                provisional = set()
                for row in rows:
                    importer = row.get("importer_evidence")
                    if (row["month"] in jp_provisional and importer
                            and importer["source_id"] == "trade_jp_estat"):
                        importer["publication_status"] = "provisional_9_digit"
                        provisional.add(row["month"])
                previous = previous_corridor_window(
                    con, product_sql, product_params, a, b, origin, destination,
                    date_from or available_periods[0], date_to or available_periods[-1],
                    available_periods[0], rows,
                ) if available_periods else None
                result = {
                    "vintage": vintage, "preview": local_preview, "periods": calendar,
                    "products": (["854232", "852351"] if hs6 == "core" else
                                 [hs6] if hs6 else ["854232", "852351", "847330"]),
                    "rows": rows, "previous": previous, "provisional_jp_imports": sorted(provisional),
                    "coverage": corridor_coverage(
                        con, product_sql, product_params, a, b, origin, destination),
                    "national_vintage": national.name if national else None,
                    "memory_detail": corridor_memory_detail(
                        con, resolved_data, cn8_vintage, rows, a, b, origin, destination),
                    "cn8_vintage": cn8_vintage or None,
                }
                payload = _CompressedJSON(to_json(result))
                _overview_history_cache[cache_key] = payload
                return payload.response(request)

            # Materialize the filtered slice once per cache miss so all
            # downstream aggregations avoid re-evaluating where_sql on panel.
            con.execute(
                f"""
                CREATE TEMP TABLE filtered_panel AS
                SELECT month, reporter, partner, hs6, flow, usd, kg, source_id, kg_estimated
                FROM panel
                WHERE {where_sql}
                """,
                [*params],
            )

            provisional = [m for m, in con.execute(f"""
                SELECT DISTINCT month FROM panel WHERE {where_sql} AND month IN ?
                  AND source_id='trade_jp_estat' AND flow='import' ORDER BY month
            """, [*params, jp_provisional]).fetchall()] if jp_provisional else []
            trend_rows = con.execute(
                """
                SELECT month, flow, SUM(usd) AS total_usd
                FROM filtered_panel
                GROUP BY month, flow
                ORDER BY month
                """
            ).fetchall()

            rep_rows = con.execute(
                """
                SELECT reporter, flow, SUM(usd) AS total_usd, COUNT(*) AS cnt,
                       LIST(DISTINCT month) FILTER (WHERE usd IS NOT NULL)
                FROM filtered_panel
                GROUP BY reporter, flow
                """
            ).fetchall()

            part_rows = con.execute(
                """
                SELECT partner, flow, SUM(usd) AS total_usd, COUNT(*) AS cnt,
                       LIST(DISTINCT month) FILTER (WHERE usd IS NOT NULL)
                FROM filtered_panel
                GROUP BY partner, flow
                """
            ).fetchall()

            # Always rank physical directions from the deduplicated panel.
            # An import fallback and an export for different products or
            # months on the same route must contribute to a single line.
            from memory_intel.api.route_metrics import globe_payload, rank_routes
            from memory_intel.orchestration.history_panel import comparable_trend
            comparison = comparable_trend(con, where_sql, params, counting)
            ranked_pairs = rank_routes(con, where_sql, params, all_pairs=True)
            mapped_routes = []
            for route in ranked_pairs:
                _, source, _, source_ok = _resolve_iso2(route["origin"])
                _, target, _, target_ok = _resolve_iso2(route["destination"])
                if source_ok and target_ok and source != target:
                    mapped_routes.append({**route, "origin": source, "destination": target})

            # The map only needs counts. Other API clients can request the full
            # chronology without sending repeated month strings to every map.
            coverage_sql = "COUNT(DISTINCT month)" if compact else "LIST(DISTINCT month ORDER BY month)"
            corr_rows = con.execute(
                f"""
                SELECT reporter, partner, flow, SUM(usd) AS total_usd, COUNT(*) AS cnt, {coverage_sql} AS coverage
                FROM filtered_panel
                GROUP BY reporter, partner, flow
                ORDER BY total_usd DESC, reporter, partner, flow
                """
            ).fetchall()

            prod_rows = con.execute(
                """
                SELECT hs6, flow, SUM(usd) AS total_usd, COUNT(*) AS cnt
                FROM filtered_panel
                GROUP BY hs6, flow
                """
            ).fetchall()

            mass_rows = con.execute(
                """
                SELECT hs6, flow, month, SUM(usd) AS total_usd, SUM(kg) AS total_kg,
                       bool_or(source_id = 'trade_eurostat_comext' AND
                               (month < '2010-01' OR (reporter = 'BE' AND month < '2014-01')))
                FROM filtered_panel
                WHERE isfinite(kg) AND kg > 0 AND isfinite(usd) AND usd >= 0
                  AND NOT coalesce(kg_estimated, false)
                GROUP BY hs6, flow, month
                HAVING isfinite(SUM(kg)) AND isfinite(SUM(usd) / SUM(kg))
                ORDER BY month
                """
            ).fetchall()

            total_obs = sum(int(cnt or 0) for _, _, _, cnt in prod_rows)
        finally:
            con.close()

        monthly_map: dict[str, dict[str, Any]] = {}
        export_total = 0.0
        import_total = 0.0
        for m, flow, val in trend_rows:
            mk = str(m)
            entry = monthly_map.setdefault(mk, {"period_key": mk, "export_usd": 0.0, "import_usd": 0.0, "total_usd": 0.0})
            v = float(val or 0.0)
            if flow == "export":
                entry["export_usd"] += v
                export_total += v
            elif flow == "import":
                entry["import_usd"] += v
                import_total += v
            entry["total_usd"] += v

        country_map: dict[str, dict[str, Any]] = {}
        exp_by_rep: dict[str, float] = defaultdict(float)
        rep_totals: dict[str, float] = defaultdict(float)
        for rep, flow, val, cnt, months in rep_rows:
            eid, adm0, name, mappable = _resolve_iso2(rep)
            v = float(val or 0.0)
            rep_totals[name] += v
            if flow == "export":
                exp_by_rep[eid] += v
            if mappable:
                cm = country_map.setdefault(adm0, {"adm0_a3": adm0, "name": name, "entity_id": eid, "export_usd": 0.0, "import_usd": 0.0, "total_usd": 0.0, "obs_count": 0})
                if flow == "export":
                    cm["export_usd"] += v
                elif flow == "import":
                    cm["import_usd"] += v
                cm["total_usd"] += v
                cm["obs_count"] += int(cnt or 0)
                cm.setdefault("_periods", {}).setdefault(flow, set()).update(months or [])

        partner_map: dict[str, dict[str, Any]] = {}
        part_totals: dict[str, float] = defaultdict(float)
        non_mappable_rail: list[dict[str, Any]] = []
        for part, flow, val, cnt, months in part_rows:
            eid, adm0, name, mappable = _resolve_iso2(part)
            v = float(val or 0.0)
            part_totals[name] += v
            if mappable:
                pm = partner_map.setdefault(adm0, {"adm0_a3": adm0, "name": name, "entity_id": eid, "export_usd": 0.0, "import_usd": 0.0, "total_usd": 0.0, "obs_count": 0})
                if flow == "export":
                    pm["export_usd"] += v
                elif flow == "import":
                    pm["import_usd"] += v
                pm["total_usd"] += v
                pm["obs_count"] += int(cnt or 0)
                pm.setdefault("_periods", {}).setdefault(flow, set()).update(months or [])
            elif len(non_mappable_rail) < 25 and v > 0:
                non_mappable_rail.append({
                    "reporter": "EU-27",
                    "partner": str(part),
                    "partner_name": name,
                    "flow_code": str(flow),
                    "value_usd": round(v, 2),
                    "obs_count": int(cnt or 0),
                })

        corridors: list[dict[str, Any]] = []
        _finish_map_coverage(country_map, partner_map)
        for rep, part, flow, val, cnt, coverage in corr_rows:
            r_eid, _, _, r_ok = _resolve_iso2(rep)
            p_eid, _, _, p_ok = _resolve_iso2(part)
            if not (r_ok and p_ok) or r_eid == p_eid:
                continue
            if leaders_only and len(corridors) == 120:
                break
            corridors.append({
                "reporter": r_eid,
                "partner": p_eid,
                "flow_code": str(flow),
                "value_usd": round(float(val or 0.0), 2),
                "obs_count": int(cnt or 0),
                "period_count": int(coverage) if compact else len(coverage),
                **({} if compact else {"periods": coverage}),
            })

        # Exporter HHI
        exp_sum = sum(v for v in exp_by_rep.values() if v > 0)
        hhi_val = round(sum((100.0 * v / exp_sum) ** 2 for v in exp_by_rep.values() if v > 0)) if exp_sum > 0 else None

        _PRODUCT_LABELS = {
            "854232": "Memory ICs, all types",
            "852351": "Solid-state storage including SSDs",
            "847330": "Computer Parts incl. Memory Modules",
        }
        prod_agg: dict[str, dict[str, Any]] = {}
        for code, flow, val, cnt in prod_rows:
            v = float(val or 0.0)
            pe = prod_agg.setdefault(str(code), {"hs6": str(code), "label": _PRODUCT_LABELS.get(str(code), f"HS {code}"), "export_usd": 0.0, "import_usd": 0.0, "total_usd": 0.0, "obs_count": 0})
            if flow == "export":
                pe["export_usd"] += v
            elif flow == "import":
                pe["import_usd"] += v
            pe["total_usd"] += v
            pe["obs_count"] += int(cnt or 0)
        _PRODUCT_SCOPES = {
            "854232": "core_memory",
            "852351": "adjacent_storage",
            "847330": "broad_proxy",
        }
        prod_grand = sum(x["total_usd"] for x in prod_agg.values()) or 1.0
        core_memory_usd = sum(p["total_usd"] for k, p in prod_agg.items() if _PRODUCT_SCOPES.get(k) == "core_memory")
        adjacent_storage_usd = sum(p["total_usd"] for k, p in prod_agg.items() if _PRODUCT_SCOPES.get(k) == "adjacent_storage")
        broad_proxy_usd = sum(p["total_usd"] for k, p in prod_agg.items() if _PRODUCT_SCOPES.get(k) == "broad_proxy")
        selected_basket_usd = sum(p["total_usd"] for p in prod_agg.values())
        share_denom_label = "selected_hs6_basket" if len(prod_agg) > 1 else "single_hs6"
        product_scope_summary = {
            "core_memory_usd": round(core_memory_usd, 2),
            "adjacent_storage_usd": round(adjacent_storage_usd, 2),
            "broad_proxy_usd": round(broad_proxy_usd, 2),
            "core_plus_storage_usd": round(core_memory_usd + adjacent_storage_usd, 2),
            "selected_basket_usd": round(selected_basket_usd, 2),
            "mixes_broad_proxy": bool(broad_proxy_usd > 0 and (core_memory_usd > 0 or adjacent_storage_usd > 0)),
            "mixes_adjacent_storage": bool(adjacent_storage_usd > 0 and core_memory_usd > 0),
            "share_denominator": share_denom_label,
        }
        product_breakdown = [
            {
                **p,
                "product_scope": _PRODUCT_SCOPES.get(p["hs6"], "other"),
                "is_core_memory": p["hs6"] == "854232",
                "export_usd": round(p["export_usd"], 2),
                "import_usd": round(p["import_usd"], 2),
                "total_usd": round(p["total_usd"], 2),
                "share_pct": round(100.0 * p["total_usd"] / prod_grand, 1),
                "basket_share_pct": round(100.0 * p["total_usd"] / prod_grand, 1),
                "share_denominator": share_denom_label,
            }
            for p in sorted(prod_agg.values(), key=lambda x: x["total_usd"], reverse=True)
        ]

        try:
            from memory_intel.orchestration.history import query_cn8_report
            cn8_breakdown, cn8_checks = query_cn8_report(
                resolved_data, date_from=date_from, date_to=date_to, vintage=cn8_vintage, parent_files=[p for p in files if p not in subscription_files and p not in national_files],
            )
        except (OSError, ValueError):
            cn8_breakdown, cn8_checks = [], {}

        mass_values = [
            {
                "hs6": str(code),
                "flow": str(flow),
                "period": str(m),
                "usd_per_kg": round(float(usd) / float(kg), 2),
                **({"coarse_comext": True} if coarse else {}),
            }
            for code, flow, m, usd, kg, coarse in mass_rows
            if kg and float(kg) > 0
        ]

        sorted_months = sorted(monthly_map.keys())
        banner_meta = snapshot_reader.load_banner_meta()
        result: dict[str, Any] = {
            "counting": counting,
            "local_preview": local_preview,
            "preview_months": preview_months,
            "snapshot_meta": {
                **banner_meta,
                "snapshot_id": f"history:{vintage}" + (f"+local:{local_preview}" if local_preview else ""),
            },
            "available_periods": available_periods,
            "provisional_jp_imports": provisional,
            "selected_period": f"{date_from}..{date_to}" if (date_from or date_to) else "all",
            "cn8_vintage": cn8_vintage if cn8_breakdown else None,
            "kpis": {
                "total_trade_usd": round(export_total + import_total, 2),
                "gross_total_label": ("Directional trade estimate" if counting == "routes"
                                      else "Gross reported values, both sides"),
                "export_usd": round(export_total, 2),
                "import_usd": round(import_total, 2),
                "net_balance_usd": None,
                "net_balance_reason": "Mirror != balance",
                "active_reporters": len(rep_totals),
                "period_count": len(sorted_months),
                "latest_period": sorted_months[-1] if sorted_months else None,
                "observation_count": total_obs,
                "observed_status_count": total_obs,
                "observed_status_pct": 100.0 if total_obs else None,
                "usd_coverage_count": total_obs,
                "usd_coverage_pct": 100.0 if total_obs else None,
                "hhi": hhi_val,
                "hhi_population": "exporter_reporters_disjoint",
                "hhi_entity_count": len(exp_by_rep),
                "hhi_classification": (
                    "highly_concentrated" if (hhi_val or 0) >= 2500
                    else "moderately_concentrated" if (hhi_val or 0) >= 1500
                    else "unconcentrated" if hhi_val is not None
                    else "unavailable"
                ),
                "top3_share_pct": None,
                "mirror_pairs_count": 0,
                "mirror_valid_count": 0,
                "mirror_incompatible_count": 0,
                "mirror_unmatched_count": 0,
                "mirror_eligible_trigger_count": 0,
                "mirror_triggers_count": 0,
                "mirror_trigger_threshold_pct": 10.0,
                "validation_issues_count": 0,
                "quarantine_count": 0,
                "stale_sources_count": 0,
            },
            "monthly_trend": [
                {
                    "period_key": mk,
                    "export_usd": round(monthly_map[mk]["export_usd"], 2),
                    "import_usd": round(monthly_map[mk]["import_usd"], 2),
                    "total_usd": round(monthly_map[mk]["total_usd"], 2),
                }
                for mk in sorted_months
            ],
            "top_reporters": [
                {"name": n, "value_usd": round(v, 2)}
                for n, v in sorted(rep_totals.items(), key=lambda x: x[1], reverse=True)[:15]
            ],
            "top_partners": [
                {"name": n, "value_usd": round(v, 2)}
                for n, v in sorted(part_totals.items(), key=lambda x: x[1], reverse=True)[:15]
            ],
            "top_corridors": corridors[:120],
            **globe_payload(mapped_routes),
            "comparable_trend": comparison,
            **({} if leaders_only else {"all_corridors": corridors}),
            "product_breakdown": product_breakdown,
            "product_scope_summary": product_scope_summary,
            "cn8_breakdown": cn8_breakdown,
            "cn8_checks": cn8_checks,
            "mass_values": mass_values,
            "country_map_values": sorted(country_map.values(), key=lambda x: x["total_usd"], reverse=True),
            "partner_map_values": sorted(partner_map.values(), key=lambda x: x["total_usd"], reverse=True),
            "map_join_spec": {"primary_key": "ADM0_A3", "fallback_key": "ISO_A3_EH", "forbidden_key": "ISO_A2"},
            "non_mappable_rail": non_mappable_rail,
            "status_counts": {"observed": total_obs},
            "alerts": [],
            "deferred_modules": [],
        }

        payload = _CompressedJSON(to_json(result))
        _overview_history_cache[cache_key] = payload
        return payload.response(request)

    _trade_history_facets_cache = _BoundedLRUCache(maxsize=64)
    _trade_history_cache = _BoundedLRUCache(maxsize=16)

    @app.get("/api/trade/history", response_model=dict[str, Any])
    def api_trade_history(
        request: Request,
        counting: str = Query("routes", pattern="^(routes|declarations)$"),
        date_from: str | None = Query(default=None),
        date_to: str | None = Query(default=None),
        origin: str | None = Query(default=None),
        destination: str | None = Query(default=None),
        reporter: str | None = Query(default=None),
        partner: str | None = Query(default=None),
        flow: str | None = Query(default=None),
        hs_code: str | None = Query(default=None),
        product_group: str | None = Query(default=None),
        customs_regime: str | None = Query(default=None),
        status: str | None = Query(default=None),
        frequency: str | None = Query(default=None),
        country_group: str | None = Query(default=None),
        include_reexports: bool = Query(default=False),
        source_id: str | None = Query(default=None),
        classification_revision: str | None = Query(default=None),
        valuation_basis: str | None = Query(default=None),
        search: str | None = Query(default=None),
        matrix_reporters: str | None = Query(default=None),
        matrix_partners: str | None = Query(default=None),
        sm_reporters: str | None = Query(default=None),
        sm_partners: str | None = Query(default=None),
        sort_by: str = Query(default="period_key"),
        sort_dir: str = Query(default="desc"),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=50, ge=1, le=500),
    ) -> Response | dict[str, Any]:

        hist_dir = resolved_data / "history"
        pointer = hist_dir / "active.txt"
        if not pointer.is_file():
            if snapshot_reader.load_banner_meta()["is_synthetic"]:
                return api_trade(
                    date_from=date_from, date_to=date_to, reporter=reporter, partner=partner,
                    flow=flow, hs_code=hs_code, product_group=product_group, source_id=source_id,
                    valuation_basis=valuation_basis, status=status, frequency=frequency, classification_revision=classification_revision,
                    customs_regime=customs_regime, country_group=country_group, search=search, include_reexports=include_reexports,
                    sort_by=sort_by, sort_dir=sort_dir, page=page, page_size=page_size,
                )
            raise HTTPException(status_code=404, detail="No active history panel found.")
        products = {"memory": "854232", "ssd": "852351", "parts": "847330"}
        if product_group and product_group not in products:
            raise HTTPException(422, "HS6 history cannot isolate this product group. See Overview for EU CN8 coverage.")
        if country_group or include_reexports or frequency not in (None, "", "M") or status not in (None, "", "observed"):
            raise HTTPException(422, "Unsupported filter for monthly HS6 history.")
        vintage = pointer.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", vintage):
            raise HTTPException(status_code=404, detail="Invalid active history pointer.")
        panel_dir = hist_dir / vintage

        cache_key = (
            vintage, counting, origin, destination,
            (date_from or "").strip(),
            (date_to or "").strip(),
            (reporter or "").strip().upper(),
            (partner or "").strip().upper(),
            (flow or "").strip().lower(),
            (hs_code or "").strip(),
            product_group, customs_regime, source_id, classification_revision, valuation_basis,
            (search or "").strip().upper(),
            (matrix_reporters or "").upper(),
            (matrix_partners or "").upper(),
            (sm_reporters or "").upper(),
            (sm_partners or "").upper(),
            sort_by,
            sort_dir,
            page,
            page_size,
        )
        cached = _trade_history_cache.get(cache_key)
        if cached is not None:
            return cached.response(request)

        files = sorted(str(p) for p in panel_dir.glob("panel_*.parquet")) + national_files + subscription_files
        if not files:
            raise HTTPException(status_code=404, detail="No history parquet files found.")

        con = history_panel.cursor(files, counting)
        try:
            facets = _trade_history_facets_cache.get((vintage, counting))
            if facets is None:
                facet_row = con.execute(
                    """
                    SELECT
                        LIST(DISTINCT month ORDER BY month) FILTER (WHERE month IS NOT NULL),
                        LIST(DISTINCT reporter ORDER BY reporter) FILTER (WHERE reporter IS NOT NULL),
                        LIST(DISTINCT partner ORDER BY partner) FILTER (WHERE partner IS NOT NULL),
                        LIST(DISTINCT flow ORDER BY flow) FILTER (WHERE flow IS NOT NULL),
                        LIST(DISTINCT hs6 ORDER BY hs6) FILTER (WHERE hs6 IS NOT NULL),
                        LIST(DISTINCT revision ORDER BY revision) FILTER (WHERE revision IS NOT NULL),
                        LIST(DISTINCT source_id ORDER BY source_id),
                        LIST(DISTINCT valuation ORDER BY valuation),
                        LIST(DISTINCT IF(source_id='trade_un_comtrade','total','direct') ORDER BY IF(source_id='trade_un_comtrade','total','direct'))
                    FROM panel
                    """
                ).fetchone()
                periods = [str(v) for v in (facet_row[0] or []) if v]
                reporters_f = [str(v) for v in (facet_row[1] or []) if v]
                partners_f = [str(v) for v in (facet_row[2] or []) if v]
                flows_f = [str(v) for v in (facet_row[3] or []) if v]
                hs_f = [str(v) for v in (facet_row[4] or []) if v]
                revs_f = [str(v) for v in (facet_row[5] or []) if v]
                facets = {
                    "reporters": reporters_f,
                    "partners": partners_f,
                    "flows": flows_f,
                    "hs_codes": hs_f,
                    "product_groups": ["Memory ICs (HS 854232)", "Solid-state storage (HS 852351)", "Computer Parts (HS 847330)"],
                    "source_ids": list(facet_row[6] or []),
                    "valuation_bases": list(facet_row[7] or []),
                    "statuses": ["observed"],
                    "periods": periods,
                    "frequencies": ["M"],
                    "classification_revisions": revs_f,
                    "customs_regimes": list(facet_row[8] or []),
                    "country_groups": [],
                }
                _trade_history_facets_cache[vintage, counting] = facets

            clauses: list[str] = ["usd IS NOT NULL"]
            params: list[Any] = []
            if date_from and date_from.strip():
                clauses.append("month >= ?")
                params.append(date_from.strip())
            if date_to and date_to.strip():
                clauses.append("month <= ?")
                params.append(date_to.strip())
            def country_filter(code):
                aliases = {"EL": "GR", "UK": "GB", "XS": "RS"}
                canonical = aliases.get(code, code)
                return [canonical] + [k for k,v in aliases.items() if v == canonical]

            for endpoint, expression in ((origin, origin_sql), (destination, destination_sql)):
                if endpoint and endpoint.strip():
                    clauses.append(f"{expression} IN ?")
                    params.append(country_filter(endpoint.strip().upper()))
            if reporter and reporter.strip():
                key = reporter.strip().upper()
                clauses.append("UPPER(reporter) IN ?")
                params.append(country_filter(key))
            if partner and partner.strip():
                key = partner.strip().upper()
                clauses.append("UPPER(partner) IN ?")
                params.append(country_filter(key))
            if flow and flow.strip():
                clauses.append("LOWER(flow) = ?")
                params.append(flow.strip().lower())
            if product_group:
                clauses.append("hs6 = ?")
                params.append(products[product_group])
            if customs_regime:
                clauses.append("IF(source_id='trade_un_comtrade','total','direct') = ?")
                params.append(customs_regime)
            if hs_code == "core":
                clauses.append("hs6 IN ('854232','852351')")
            elif hs_code and hs_code.strip():
                clauses.append("hs6 LIKE ?")
                params.append(f"{hs_code.strip()}%")
            for column, value in (("source_id", source_id), ("valuation", valuation_basis),
                                  ("revision", classification_revision)):
                if value:
                    clauses.append(f"{column} = ?")
                    params.append(value)
            if search and search.strip():
                q = f"%{search.strip().upper()}%"
                clauses.append("(UPPER(reporter) LIKE ? OR UPPER(partner) LIKE ? OR UPPER(hs6) LIKE ? OR UPPER(flow) LIKE ?)")
                params.extend([q, q, q, q])
            where_sql = " AND ".join(clauses)

            sort_col_map = {
                "origin": origin_sql,
                "destination": destination_sql,
                "period_key": "month",
                "reporter_name_native": "reporter",
                "partner_name_native": "partner",
                "flow_code": "flow",
                "product_code_native": "hs6",
                "derived_usd_value": "usd",
                "canonical_usd_value": "usd",
                "quantity_1": "kg",
            }
            order_col = sort_col_map.get(sort_by, "month")
            order_dir = "ASC" if sort_dir.lower() == "asc" else "DESC"
            offset = (page - 1) * page_size

            total_count = int(
                con.execute(f"SELECT COUNT(*) FROM panel WHERE {where_sql}", [*params]).fetchone()[0] or 0
            )
            page_rows = con.execute(
                f"""
                SELECT month, reporter, partner, hs6, flow, revision, euros, usd, kg, source_id, valuation,
                       qty, qty_unit, kg_estimated, re_export_flag, native_currency, native_value
                FROM panel
                WHERE {where_sql}
                ORDER BY {order_col} {order_dir}, usd DESC, month, reporter, partner, hs6, flow
                LIMIT ? OFFSET ?
                """,
                [*params, page_size, offset],
            ).fetchall()

            rank_rows = con.execute(
                f"SELECT reporter, SUM(usd) AS v FROM panel WHERE {where_sql} GROUP BY reporter ORDER BY v DESC LIMIT 12",
                [*params],
            ).fetchall()
            part_rank_rows = con.execute(
                f"SELECT partner, SUM(usd) AS v FROM panel WHERE {where_sql} GROUP BY partner ORDER BY v DESC LIMIT 12",
                [*params],
            ).fetchall()
            comp_rows = con.execute(
                f"SELECT hs6, SUM(usd) AS v FROM panel WHERE {where_sql} GROUP BY hs6 ORDER BY v DESC",
                [*params],
            ).fetchall()
            top_reps = [str(r[0]) for r in rank_rows[:8]]
            top_parts = [str(r[0]) for r in part_rank_rows[:10]]
            custom_reps = [
                c.strip().upper()
                for c in (matrix_reporters or "").split(",")
                if re.fullmatch(r"[A-Za-z]{2}", c.strip())
            ][:14]
            custom_parts = [
                c.strip().upper()
                for c in (matrix_partners or "").split(",")
                if re.fullmatch(r"[A-Za-z]{2}", c.strip())
            ][:14]
            m_reps = custom_reps if custom_reps else top_reps
            m_parts = custom_parts if custom_parts else top_parts
            matrix_cells: list[dict[str, Any]] = []
            if m_reps and m_parts:
                rep_in = ",".join(f"'{r}'" for r in m_reps)
                part_in = ",".join(f"'{p}'" for p in m_parts)
                mrows = con.execute(
                    f"""
                    SELECT reporter, partner, SUM(usd) AS v
                    FROM panel
                    WHERE {where_sql} AND reporter IN ({rep_in}) AND partner IN ({part_in})
                    GROUP BY reporter, partner
                    """,
                    [*params],
                ).fetchall()
                matrix_cells = [
                    {"reporter": str(r), "partner": str(p), "value_usd": round(float(v or 0.0), 2)}
                    for r, p, v in mrows
                ]
            all_rep_sums = con.execute(
                f"SELECT reporter, SUM(usd) AS v FROM panel WHERE {where_sql} GROUP BY reporter",
                [*params],
            ).fetchall()
            custom_sm_part = [
                c.strip().upper()
                for c in (sm_partners or "").split(",")
                if re.fullmatch(r"[A-Za-z]{2}", c.strip())
            ][:12]
            custom_sm = [
                c.strip().upper()
                for c in (sm_reporters or "").split(",")
                if re.fullmatch(r"[A-Za-z]{2}", c.strip())
            ][:12]
            if custom_sm_part:
                sm_reps = custom_sm_part
                sm_col = "partner"
            else:
                sm_reps = custom_sm if custom_sm else top_reps[:6]
                sm_col = "reporter"
            small_mult_rows: list[tuple[Any, ...]] = []
            if sm_reps:
                rep_in6 = ",".join(f"'{r}'" for r in sm_reps)
                small_mult_rows = con.execute(
                    f"""
                    SELECT {sm_col}, month, SUM(usd) AS v
                    FROM panel
                    WHERE {where_sql} AND {sm_col} IN ({rep_in6})
                    GROUP BY {sm_col}, month
                    ORDER BY month
                    """,
                    [*params],
                ).fetchall()
        finally:
            con.close()

        _PLAB = {
            "854232": "Memory ICs (HS 854232)",
            "852351": "Solid-state storage (HS 852351)",
            "847330": "Computer Parts (HS 847330)",
        }
        rows_out = [
            {
                "observation_id": f"hist_{m}_{rep}_{part}_{hs6}_{fl}",
                "source_id": source,
                "dataset_id": ("UN Comtrade subscription" if subscription_files else "UN Comtrade preview") if source == "trade_un_comtrade" else ("DS-045409" if source == "trade_eurostat_comext" else source),
                "reporter_code_native": str(rep),
                "reporter_name_native": str(rep),
                "partner_code_native": str(part),
                "partner_name_native": str(part),
                "flow_code": str(fl),
                "period_key": str(m),
                "frequency": "M",
                "product_code_native": str(hs6),
                "product_desc_native": _PLAB.get(str(hs6), f"HS {hs6}"),
                "classification_system": "HS",
                "classification_revision": str(rev or "HS2022"),
                "customs_regime": "total" if source == "trade_un_comtrade" else "direct",
                "native_value": float(native) if native is not None else None,
                "native_currency": currency,
                "source_usd_value": float(usd) if currency == "USD" else None,
                "derived_usd_value": None if currency == "USD" else round(float(usd), 2),
                "canonical_usd_value": round(float(usd), 2) if usd is not None else None,
                "quantity_1": round(float(kg), 2) if kg is not None else None,
                "quantity_1_unit": "kg",
                "implied_unit_value_usd": round(float(usd) / float(kg), 2) if (usd is not None and kg and float(kg) > 0) else None,
                "unit_value_valid": bool(usd is not None and kg and float(kg) > 0),
                "valuation_basis": basis,
                "re_export_indicator": {"direct_only": False, "re_export_only": True}.get(flag),
                "re_export_flag": flag,
                "kg_estimated": estimated,
                "quantity_2": qty,
                "quantity_2_unit": unit,
                "quality_status": "observed",
                "licence_status": "local_only" if source == "trade_un_comtrade" else "permitted",
                "vintage_id": local_preview if source == "trade_un_comtrade" else (
                    national.name if national and source != "trade_eurostat_comext" else vintage),
                "is_synthetic": False,
            }
            for m, rep, part, hs6, fl, rev, eur, usd, kg, source, basis, qty, unit, estimated, flag, currency, native in page_rows
        ]

        hhi_total = sum(float(v or 0.0) for _, v in all_rep_sums if v and float(v) > 0)
        hhi_score = (
            round(sum((100.0 * float(v) / hhi_total) ** 2 for _, v in all_rep_sums if v and float(v) > 0))
            if hhi_total > 0
            else None
        )
        top3_sum = sum(float(v or 0.0) for _, v in rank_rows[:3])
        sm_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for rep, m, v in small_mult_rows:
            sm_map[str(rep)].append({"period_key": str(m), "value_usd": round(float(v or 0.0), 2), "status": "observed"})

        banner_meta = snapshot_reader.load_banner_meta()
        result: dict[str, Any] = {
            "counting": counting,
            "local_preview": local_preview,
            "preview_months": preview_months,
            "snapshot_meta": {**banner_meta, "snapshot_id": f"history:{vintage}" + (f"+local:{local_preview}" if local_preview else "")},
            "rows": rows_out,
            "total_count": total_count,
            "page": page,
            "page_size": page_size,
            "sort_by": sort_by,
            "sort_dir": "asc" if sort_dir.lower() == "asc" else "desc",
            "active_filters": {
                k: v for k, v in {
                    "date_from": date_from, "date_to": date_to, "reporter": reporter,
                    "partner": partner, "flow": flow, "hs_code": hs_code, "search": search, "source_id": source_id,
                    "classification_revision": classification_revision, "valuation_basis": valuation_basis,
                }.items() if v
            },
            "facets": facets,
            "aggregations": {
                "rankings": [{"entity": str(r), "value_usd": round(float(v or 0.0), 2)} for r, v in rank_rows],
                "partner_rankings": [{"entity": str(p), "value_usd": round(float(v or 0.0), 2)} for p, v in part_rank_rows],
                "small_multiples": [{"entity": r, "series": sm_map.get(r, [])} for r in sm_reps],
                "corridor_matrix": {"reporters": m_reps, "partners": m_parts, "cells": matrix_cells},
                "composition": [{"product_group": _PLAB.get(str(c), f"HS {c}"), "value_usd": round(float(v or 0.0), 2)} for c, v in comp_rows],
                "hhi": {
                    "hhi": hhi_score,
                    "top3_share_pct": round(100.0 * top3_sum / hhi_total, 1) if hhi_total > 0 else None,
                    "classification": (
                        "highly_concentrated" if (hhi_score or 0) >= 2500
                        else "moderately_concentrated" if (hhi_score or 0) >= 1500
                        else "unconcentrated" if hhi_score is not None
                        else "unavailable"
                    ),
                    "entity_count": len(all_rep_sums),
                    "total_usd": round(hhi_total, 2),
                },
            },
        }
        payload = _CompressedJSON(to_json(result))
        _trade_history_cache[cache_key] = payload
        return payload.response(request)

    _trade_facets_cache: dict[str | None, dict[str, list[str]]] = {}
    _trade_cache: dict[tuple[Any, ...], dict[str, Any]] = {}

    @app.get("/api/trade")
    def api_trade(
        date_from: str | None = Query(default=None),
        date_to: str | None = Query(default=None),
        reporter: str | None = Query(default=None),
        partner: str | None = Query(default=None),
        flow: str | None = Query(default=None),
        hs_code: str | None = Query(default=None),
        product_group: str | None = Query(default=None),
        source_id: str | None = Query(default=None),
        valuation_basis: str | None = Query(default=None),
        status: str | None = Query(default=None),
        frequency: str | None = Query(default=None),
        classification_revision: str | None = Query(default=None),
        customs_regime: str | None = Query(default=None),
        country_group: str | None = Query(default=None),
        search: str | None = Query(default=None),
        include_reexports: bool = Query(default=False),
        sort_by: str = Query(default="period_key"),
        sort_dir: str = Query(default="desc"),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=50, ge=1, le=500),
    ) -> dict[str, Any]:
        bundle = snapshot_reader.load_active()
        trade_key = (
            bundle.snapshot_id,
            date_from,
            date_to,
            reporter,
            partner,
            flow,
            hs_code,
            product_group,
            source_id,
            valuation_basis,
            status,
            frequency,
            classification_revision,
            customs_regime,
            country_group,
            search,
            include_reexports,
            sort_by,
            sort_dir,
            page,
            page_size,
        )
        cached_trade = _trade_cache.get(trade_key)
        if cached_trade is not None:
            return cached_trade

        all_rows = snapshot_reader.merged_observations(bundle)
        geo_data = catalog.load_geography()
        geo_groups = geo_data.get("groups") or []
        group_members: set[str] | None = None
        if country_group and country_group.strip():
            cg = country_group.strip().upper()
            for grp in geo_groups:
                if str(grp.get("group_id") or "").upper() == cg:
                    group_members = {
                        str(m.get("entity_id") or "").upper()
                        for m in (grp.get("members") or [])
                        if m.get("entity_id")
                    }
                    if grp.get("aggregate_entity_id"):
                        group_members.add(str(grp["aggregate_entity_id"]).upper())
                    break
            if group_members is None:
                group_members = set()

        filtered = _apply_trade_filters(
            all_rows,
            date_from=date_from,
            date_to=date_to,
            reporter=reporter,
            partner=partner,
            flow=flow,
            hs_code=hs_code,
            product_group=product_group,
            source_id=source_id,
            valuation_basis=valuation_basis,
            status=status,
            search=search,
            include_reexports=include_reexports,
            frequency=frequency,
            classification_revision=classification_revision,
            customs_regime=customs_regime,
            country_group_members=group_members,
        )

        allowed_sorts = {
            "period_key",
            "reporter_name_native",
            "partner_name_native",
            "flow_code",
            "product_code_native",
            "canonical_usd_value",
            "native_value",
            "implied_unit_value_usd",
            "valuation_basis",
            "quality_status",
            "source_id",
        }
        sort_key = sort_by if sort_by in allowed_sorts else "period_key"
        reverse = sort_dir.lower() != "asc"

        def _sort_val(item: dict[str, Any]) -> tuple[int, Any]:
            val = item.get(sort_key)
            if val is None:
                return (1, "")
            if isinstance(val, (int, float)):
                return (0, float(val))
            return (0, str(val).lower())

        sorted_rows = sorted(filtered, key=_sort_val, reverse=reverse)
        total_count = len(sorted_rows)
        start = (page - 1) * page_size
        page_rows = sorted_rows[start : start + page_size]

        # Aggregations on filtered disjoint dataset (M02, M03, M04)
        from memory_intel.derived.indicators import compute_hhi as _grouped_hhi
        from memory_intel.derived.metrics import (
            build_calendar_small_multiples,
            resolve_disjoint_rows,
        )

        disjoint_filtered, _trade_excl = resolve_disjoint_rows(
            filtered, include_reexports=include_reexports
        )
        rep_totals: dict[str, float] = defaultdict(float)
        partner_totals: dict[str, float] = defaultdict(float)
        partner_hhi_items: list[dict[str, Any]] = []
        comp_totals: dict[str, float] = defaultdict(float)
        corridor_matrix_map: dict[tuple[str, str], float] = defaultdict(float)

        for row in disjoint_filtered:
            val = _numeric_usd(row)
            if val is None:
                continue
            rep = str(row.get("reporter_name_native") or row.get("reporter_code_native") or "Unknown")
            par = str(row.get("partner_name_native") or row.get("partner_code_native") or "Unknown")
            par_id = str(row.get("partner_entity_id") or row.get("partner_code_native") or par)
            if val > 0:
                rep_totals[rep] += val
                if not _is_non_mappable(row):
                    partner_totals[par] += val
                    partner_hhi_items.append({"entity_id": par_id, "canonical_usd_value": val})
                comp_totals[_product_group_label(row)] += val
                corridor_matrix_map[(rep, par)] += val

        rankings = [
            {"entity": k, "value_usd": round(v, 2)}
            for k, v in sorted(rep_totals.items(), key=lambda x: x[1], reverse=True)
        ]
        partner_rankings = [
            {"entity": k, "value_usd": round(v, 2)}
            for k, v in sorted(partner_totals.items(), key=lambda x: x[1], reverse=True)
        ]
        # M03: independent calendar with null gaps & status reasons (never 0.0 for confidential/absent).
        small_multiples = build_calendar_small_multiples(disjoint_filtered, max_entities=8)
        corridor_matrix = {
            "reporters": sorted({k[0] for k in corridor_matrix_map}),
            "partners": sorted({k[1] for k in corridor_matrix_map}),
            "cells": [
                {"reporter": k[0], "partner": k[1], "value_usd": round(v, 2)}
                for k, v in corridor_matrix_map.items()
            ],
        }
        composition = [
            {"product_group": k, "value_usd": round(v, 2)}
            for k, v in sorted(comp_totals.items(), key=lambda x: x[1], reverse=True)
        ]
        # M04: explicit partner HHI population — NO silent fallback to reporters.
        partner_hhi_res = _grouped_hhi(partner_hhi_items)
        hhi_payload = {
            "hhi": partner_hhi_res["hhi_rounded"],
            "entity_count": partner_hhi_res["entity_count"],
            "population": "disjoint_partners",
            "classification": (
                "highly_concentrated"
                if (partner_hhi_res["hhi_rounded"] or 0) >= 2500
                else "moderately_concentrated"
                if (partner_hhi_res["hhi_rounded"] or 0) >= 1500
                else "unconcentrated"
                if partner_hhi_res["hhi_rounded"] is not None
                else "unavailable"
            ),
            "top3_share_pct": None,
            "excluded_aggregates": partner_hhi_res["excluded_aggregates"],
        }

        # Facets from full unfiltered snapshot (single-pass, cached per snapshot_id)
        facets = _trade_facets_cache.get(bundle.snapshot_id)
        if facets is None:
            f_reporters: set[str] = set()
            f_partners: set[str] = set()
            f_flows: set[str] = set()
            f_hs: set[str] = set()
            f_sources: set[str] = set()
            f_val_bases: set[str] = set()
            f_statuses: set[str] = set()
            f_periods: set[str] = set()
            f_freqs: set[str] = set()
            f_revs: set[str] = set()
            f_regimes: set[str] = set()
            for r in all_rows:
                rep_v = r.get("reporter_name_native") or r.get("reporter_code_native")
                if rep_v:
                    f_reporters.add(str(rep_v))
                par_v = r.get("partner_name_native") or r.get("partner_code_native")
                if par_v:
                    f_partners.add(str(par_v))
                fl_v = r.get("flow_code")
                if fl_v:
                    f_flows.add(str(fl_v))
                hs_v = r.get("product_code_native")
                if hs_v:
                    f_hs.add(str(hs_v))
                src_v = r.get("source_id")
                if src_v:
                    f_sources.add(str(src_v))
                vb_v = r.get("valuation_basis")
                if vb_v:
                    f_val_bases.add(str(vb_v))
                st_v = r.get("quality_status")
                if st_v:
                    f_statuses.add(str(st_v))
                pk_v = r.get("period_key")
                if pk_v:
                    f_periods.add(str(pk_v))
                fr_v = r.get("frequency")
                if fr_v:
                    f_freqs.add(str(fr_v))
                rv_v = r.get("classification_revision") or r.get("hs_version")
                if rv_v:
                    f_revs.add(str(rv_v))
                rg_v = r.get("customs_regime") or r.get("trade_system")
                if rg_v:
                    f_regimes.add(str(rg_v))
            facets = {
                "reporters": sorted(f_reporters),
                "partners": sorted(f_partners),
                "flows": sorted(f_flows),
                "hs_codes": sorted(f_hs),
                "product_groups": ["Memory ICs (HS 854232)", "Solid-state storage (HS 852351)", "DRAM", "Flash"],
                "source_ids": sorted(f_sources),
                "valuation_bases": sorted(f_val_bases),
                "statuses": sorted(f_statuses),
                "periods": sorted(f_periods),
                "frequencies": sorted(f_freqs),
                "classification_revisions": sorted(f_revs),
                "customs_regimes": sorted(f_regimes),
                "country_groups": sorted(
                    {str(g.get("group_id")) for g in geo_groups if g.get("group_id")}
                ),
            }
            if len(_trade_facets_cache) > 8:
                _trade_facets_cache.clear()
            _trade_facets_cache[bundle.snapshot_id] = facets

        active_filters = {
            k: v
            for k, v in {
                "date_from": date_from,
                "date_to": date_to,
                "reporter": reporter,
                "partner": partner,
                "flow": flow,
                "hs_code": hs_code,
                "product_group": product_group,
                "source_id": source_id,
                "valuation_basis": valuation_basis,
                "status": status,
                "frequency": frequency,
                "classification_revision": classification_revision,
                "customs_regime": customs_regime,
                "country_group": country_group,
                "search": search,
            }.items()
            if v is not None and str(v).strip() != ""
        }

        payload_trade = {
            "snapshot_meta": bundle.banner_meta(),
            "rows": page_rows,
            "total_count": total_count,
            "page": page,
            "page_size": page_size,
            "sort_by": sort_key,
            "sort_dir": "desc" if reverse else "asc",
            "active_filters": active_filters,
            "facets": facets,
            "aggregations": {
                "rankings": rankings,
                "partner_rankings": partner_rankings,
                "small_multiples": small_multiples,
                "corridor_matrix": corridor_matrix,
                "composition": composition,
                "hhi": hhi_payload,
            },
        }
        if len(_trade_cache) > 64:
            _trade_cache.clear()
        _trade_cache[trade_key] = payload_trade
        return payload_trade

    @app.get("/api/mirror")
    def api_mirror(
        discrepancy_only: bool = Query(default=False),
        period: str | None = Query(default=None),
        search: str | None = Query(default=None),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=200, ge=1, le=2000),
    ) -> dict[str, Any]:
        bundle = snapshot_reader.load_active()
        pairs = list(bundle.mirror_comparisons)
        if discrepancy_only:
            pairs = [p for p in pairs if bool(p.get("exceeds_trigger"))]
        if period and period.strip():
            pairs = [p for p in pairs if str(p.get("period_key") or "") == period.strip()]
        if search and search.strip():
            q = search.strip().lower()
            pairs = [
                p
                for p in pairs
                if q in " ".join(
                    str(p.get(k) or "")
                    for k in (
                        "reporter_entity_id",
                        "partner_entity_id",
                        "product_equivalence_key",
                        "compatibility_status",
                        "caveats",
                    )
                ).lower()
            ]
        from memory_intel.derived.metrics import compute_mirror_counts
        counts = compute_mirror_counts(bundle.mirror_comparisons)
        flagged_count = counts["triggers_count"]
        total_filtered = len(pairs)
        start = (page - 1) * page_size
        page_pairs = pairs[start : start + page_size]
        return {
            "snapshot_meta": bundle.banner_meta(),
            "pairs": page_pairs,
            "page": page,
            "page_size": page_size,
            "total_count": total_filtered,
            "all_pairs_count": len(bundle.mirror_comparisons),
            "counts": counts,
            "flagged_count": flagged_count,
            "trigger_threshold_pct": 10.0,
            "reconciliation_policy": (
                "No silent reconciliation or FOB/CIF adjustment is applied. "
                "Reporter (typically FOB) and partner (typically CIF) bases remain explicitly separated."
            ),
            "freight_insurance_note": (
                "Typical ocean/air freight and insurance reference bands (approx. 2%–8% of FOB) "
                "are shown as informational context only and are NEVER subtracted from observed values."
            ),
        }

    @app.get("/api/evidence")
    def api_evidence() -> dict[str, Any]:
        bundle = snapshot_reader.load_active()
        all_sources = catalog.load_sources()
        qual_sources = [s for s in all_sources if s.get("module") == "qualitative"]
        leads = catalog.load_discovery_leads()
        return {
            "snapshot_meta": bundle.banner_meta(),
            "qualitative_sources": qual_sources,
            "catalog_sources": all_sources,
            "leads": leads,
            "qualitative_items": bundle.qualitative_items,
            "isolation_policy": (
                "Qualitative commentary and UNVERIFIED_LEAD items are strictly isolated from "
                "numeric trade totals, rankings, HHI, and mirror comparisons."
            ),
        }

    @app.get("/api/methodology")
    def api_methodology() -> dict[str, Any]:
        bundle = snapshot_reader.load_active()
        app_cfg = catalog.load_app_config()
        all_sources = catalog.load_sources()
        validation_rules = catalog.load_validation_rules()
        rights_summary: dict[str, int] = defaultdict(int)
        for src in all_sources:
            rights_summary[str(src.get("rights_decision") or "pending_review")] += 1

        obs_schema_path = root / "schemas" / "observation.schema.json"
        obs_schema: dict[str, Any] = {}
        if obs_schema_path.is_file():
            obs_schema = json.loads(obs_schema_path.read_text(encoding="utf-8"))
        native_fields_count = len(obs_schema.get("properties") or {})
        observation_status_states = len(
            (obs_schema.get("$defs") or {}).get("observation_status", {}).get("enum") or []
        )

        return {
            "snapshot_meta": bundle.banner_meta(),
            "formulas": catalog.load_formulas(),
            "validation_rules": validation_rules,
            "validation_thresholds": app_cfg.get("validation_thresholds") or {},
            "glossary": catalog.load_glossary(),
            "product_taxonomy": catalog.load_taxonomy(),
            "geography": catalog.load_geography(),
            "rights_summary": {
                "total_sources": len(all_sources),
                "by_decision": dict(rights_summary),
                "blocked_count": sum(1 for s in all_sources if s.get("status") == "blocked"),
            },
            "deferred_modules": catalog.load_deferred_modules(),
            "data_dictionary_summary": {
                "native_fields_count": native_fields_count,
                "observation_status_states": observation_status_states,
                "mirror_join_keys": len(MIRROR_JOIN_KEYS),
                "validation_rules_count": len(validation_rules),
                "reference_doc": "schemas/observation.schema.json",
            },
        }

    def _load_snapshot_or_error(snapshot_id: str | None) -> SnapshotBundle:
        try:
            return snapshot_reader.load_snapshot(snapshot_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid snapshot_id") from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Snapshot not found") from exc

    @app.get("/api/briefing")
    def api_briefing() -> dict[str, Any]:
        bundle = snapshot_reader.load_active()
        rows = snapshot_reader.merged_observations(bundle)
        overview_data = _overview_cache.get((bundle.snapshot_id, "", ""))
        if overview_data is None:
            overview_data = _compute_overview(bundle, rows)
        sections = _build_briefing_sections(bundle, rows, catalog, overview_data)
        return {
            "snapshot_meta": bundle.banner_meta(),
            "title": "Global Memory Industry Intelligence — Executive Briefing",
            "sections": sections,
            "section_count": len(sections),
            "charts": {
                "monthly_trend": overview_data["monthly_trend"],
                "top_reporters": overview_data["top_reporters"],
                "top_corridors": overview_data["top_corridors"],
                "mirror_gaps": [
                    {
                        "pair": f"{m.get('reporter_entity_id')}→{m.get('partner_entity_id')}",
                        "period_key": m.get("period_key"),
                        "sym_pct_diff": m.get("sym_pct_diff"),
                        "exceeds_trigger": bool(m.get("exceeds_trigger")),
                    }
                    for m in bundle.mirror_comparisons
                ],
            },
        }

    @app.get("/api/briefing/html")
    def api_briefing_html(
        snapshot_id: str | None = Query(default=None),
        generated_ts: str | None = Query(default=None),
    ) -> Response:
        bundle = _load_snapshot_or_error(snapshot_id)
        rows = snapshot_reader.merged_observations(bundle)
        html = render_html_briefing(
            bundle,
            catalog=catalog,
            rows=rows,
            generated_ts=generated_ts,
        )
        filename = f"memory_intel_briefing_{bundle.snapshot_id or 'none'}.html"
        return Response(
            content=html.encode("utf-8"),
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
            },
        )

    def _prefilter_extended_trade_rows(
        rows: list[dict[str, Any]],
        *,
        frequency: str | None,
        classification_revision: str | None,
        customs_regime: str | None,
        country_group: str | None,
        include_reexports: bool,
    ) -> list[dict[str, Any]]:
        if not any(
            v and v.strip()
            for v in (frequency, classification_revision, customs_regime, country_group)
        ):
            return rows
        group_members: set[str] | None = None
        if country_group and country_group.strip():
            cg = country_group.strip().upper()
            for grp in (catalog.load_geography().get("groups") or []):
                if str(grp.get("group_id") or "").upper() == cg:
                    group_members = {
                        str(m.get("entity_id") or "").upper()
                        for m in (grp.get("members") or [])
                        if m.get("entity_id")
                    }
                    if grp.get("aggregate_entity_id"):
                        group_members.add(str(grp["aggregate_entity_id"]).upper())
                    break
            if group_members is None:
                group_members = set()
        return _apply_trade_filters(
            rows,
            frequency=frequency,
            classification_revision=classification_revision,
            customs_regime=customs_regime,
            country_group_members=group_members,
            include_reexports=include_reexports,
        )

    @app.get("/api/exports/csv")
    def api_exports_csv(
        date_from: str | None = Query(default=None),
        date_to: str | None = Query(default=None),
        reporter: str | None = Query(default=None),
        partner: str | None = Query(default=None),
        flow: str | None = Query(default=None),
        hs_code: str | None = Query(default=None),
        product_group: str | None = Query(default=None),
        source_id: str | None = Query(default=None),
        valuation_basis: str | None = Query(default=None),
        status: str | None = Query(default=None),
        frequency: str | None = Query(default=None),
        classification_revision: str | None = Query(default=None),
        customs_regime: str | None = Query(default=None),
        country_group: str | None = Query(default=None),
        search: str | None = Query(default=None),
        include_reexports: bool = Query(default=False),
        bom: bool = Query(default=False),
        include_caveats_header: bool = Query(default=False),
        snapshot_id: str | None = Query(default=None),
        generated_ts: str | None = Query(default=None),
    ) -> Response:
        bundle = _load_snapshot_or_error(snapshot_id)
        rows = snapshot_reader.merged_observations(bundle)
        rows = _prefilter_extended_trade_rows(
            rows,
            frequency=frequency,
            classification_revision=classification_revision,
            customs_regime=customs_regime,
            country_group=country_group,
            include_reexports=include_reexports,
        )
        filters = {
            "date_from": date_from,
            "date_to": date_to,
            "reporter": reporter,
            "partner": partner,
            "flow": flow,
            "hs_code": hs_code,
            "product_group": product_group,
            "source_id": source_id,
            "valuation_basis": valuation_basis,
            "status": status,
            "search": search,
            "include_reexports": include_reexports,
        }
        payload, meta = export_csv(
            bundle,
            rows,
            bom=bom,
            include_caveats_header=include_caveats_header,
            filters=filters,
            generated_ts=generated_ts,
        )
        filename = f"memory_intel_trade_{bundle.snapshot_id or 'none'}.csv"
        return Response(
            content=payload,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-Snapshot-Id": str(meta["snapshot_id"] or "none"),
                "X-Manifest-Sha256": str(meta["manifest_sha256"]),
                "X-Row-Count": str(meta["row_count"]),
                "X-Data-Label": str(meta["data_label"]),
            },
        )

    @app.get("/api/exports/json")
    def api_exports_json(
        date_from: str | None = Query(default=None),
        date_to: str | None = Query(default=None),
        reporter: str | None = Query(default=None),
        partner: str | None = Query(default=None),
        flow: str | None = Query(default=None),
        hs_code: str | None = Query(default=None),
        product_group: str | None = Query(default=None),
        source_id: str | None = Query(default=None),
        valuation_basis: str | None = Query(default=None),
        status: str | None = Query(default=None),
        frequency: str | None = Query(default=None),
        classification_revision: str | None = Query(default=None),
        customs_regime: str | None = Query(default=None),
        country_group: str | None = Query(default=None),
        search: str | None = Query(default=None),
        include_reexports: bool = Query(default=False),
        snapshot_id: str | None = Query(default=None),
        generated_ts: str | None = Query(default=None),
    ) -> Response:
        bundle = _load_snapshot_or_error(snapshot_id)
        rows = snapshot_reader.merged_observations(bundle)
        rows = _prefilter_extended_trade_rows(
            rows,
            frequency=frequency,
            classification_revision=classification_revision,
            customs_regime=customs_regime,
            country_group=country_group,
            include_reexports=include_reexports,
        )
        filters = {
            "date_from": date_from,
            "date_to": date_to,
            "reporter": reporter,
            "partner": partner,
            "flow": flow,
            "hs_code": hs_code,
            "product_group": product_group,
            "source_id": source_id,
            "valuation_basis": valuation_basis,
            "status": status,
            "search": search,
            "include_reexports": include_reexports,
        }
        envelope = export_json(
            bundle,
            rows,
            filters=filters,
            generated_ts=generated_ts,
        )
        records = envelope.pop("records", [])
        filename = f"memory_intel_trade_{bundle.snapshot_id or 'none'}.json"
        from fastapi.responses import StreamingResponse

        def _iter_json_chunks():
            header_parts = ["{"]
            for key in sorted(envelope):
                header_parts.append(json.dumps(key, ensure_ascii=False))
                header_parts.append(":")
                header_parts.append(
                    json.dumps(envelope[key], sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                )
                header_parts.append(",")
            header_parts.append('"records":[')
            yield "".join(header_parts).encode("utf-8")

            batch: list[str] = []
            batch_bytes = 0
            for idx, row in enumerate(records):
                encoded = json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                piece = f",{encoded}" if idx else encoded
                batch.append(piece)
                batch_bytes += len(piece)
                if batch_bytes >= 65536:
                    yield "".join(batch).encode("utf-8")
                    batch.clear()
                    batch_bytes = 0
            if batch:
                yield "".join(batch).encode("utf-8")
            yield b"]}"

        return StreamingResponse(
            _iter_json_chunks(),
            media_type="application/json; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
            },
        )

    @app.get("/api/operator/snapshots")
    def api_operator_snapshots() -> dict[str, Any]:
        snaps = snapshot_reader.list_snapshots()
        last_good = snapshot_reader.get_last_good_id()
        app_cfg = catalog.load_app_config()
        cap_gb = float((app_cfg.get("retention") or {}).get("disk_warning_cap_gb", 10))
        disk_bytes = _directory_size_bytes(resolved_data)
        return {
            "last_good_snapshot_id": last_good,
            "snapshots": snaps,
            "count": len(snaps),
            "disk_usage_bytes": disk_bytes,
            "disk_warning_cap_gb": cap_gb,
            "disk_warning": disk_bytes >= cap_gb * (1024**3),
        }

    @app.get("/api/operator/quarantine")
    def api_operator_quarantine(
        page: int | None = Query(default=None, ge=1),
        page_size: int | None = Query(default=None, ge=1, le=500),
    ) -> dict[str, Any]:
        bundle = snapshot_reader.load_active()
        quarantine_all = bundle.quarantine_queue
        issues_all = bundle.validation_issues
        q_count = len(quarantine_all)
        i_count = len(issues_all)
        if page is None and page_size is None:
            return {
                "snapshot_meta": bundle.banner_meta(),
                "quarantine_queue": quarantine_all,
                "validation_issues": issues_all,
                "quarantine_count": q_count,
                "issues_count": i_count,
            }
        eff_page = page or 1
        eff_size = page_size or 100
        start = (eff_page - 1) * eff_size
        end = start + eff_size
        return {
            "snapshot_meta": bundle.banner_meta(),
            "quarantine_queue": quarantine_all[start:end],
            "validation_issues": issues_all[start:end],
            "quarantine_count": q_count,
            "issues_count": i_count,
            "total": max(q_count, i_count),
            "page": eff_page,
            "page_size": eff_size,
        }

    @app.get("/api/operator/audit")
    def api_operator_audit(limit: int = Query(default=100, ge=1, le=1000)) -> dict[str, Any]:
        entries = audit_log.read_events()
        valid, errors = audit_log.verify_chain()
        return {
            "entries": list(reversed(entries[-limit:])),
            "total_entries": len(entries),
            "integrity": {
                "valid": valid,
                "checked_count": len(entries),
                "errors": errors,
            },
        }

    @app.get("/api/operator/sources")
    def api_operator_sources() -> dict[str, Any]:
        import os
        app_cfg = catalog.load_app_config()
        gate = app_cfg.get("gate_status") or {}
        sources = catalog.load_sources()
        bundle = snapshot_reader.load_active()
        manifest = bundle.manifest or {}
        stale_set = set(manifest.get("stale_sources") or [])
        vintages = manifest.get("source_vintages") or {}
        obs_counts: dict[str, int] = defaultdict(int)
        for row in snapshot_reader.merged_observations(bundle):
            sid = str(row.get("source_id") or "")
            if sid:
                obs_counts[sid] += 1
        enriched = [
            {
                **s,
                "is_stale": s["source_id"] in stale_set,
                "last_vintage": vintages.get(s["source_id"]),
                "row_count": obs_counts.get(s["source_id"], 0),
            }
            for s in sources
        ]
        return {
            "gate_1_approved": bool(gate.get("gate_1_approved", False)),
            "live_ingestion_enabled": bool(gate.get("live_ingestion_enabled", False)),
            "refresh_available": not bool(os.getenv("K_SERVICE")),
            "total_count": len(enriched),
            "blocked_count": sum(1 for s in enriched if s.get("status") == "blocked"),
            "active_snapshot": {
                "snapshot_id": bundle.snapshot_id,
                "created_ts": manifest.get("created_ts"),
                "data_label": bundle.data_label,
                "software_version": manifest.get("software_version"),
                "schema_version": manifest.get("schema_version"),
                "methodology_version": manifest.get("methodology_version"),
                "calculation_version": manifest.get("calculation_version"),
                "taxonomy_version": manifest.get("taxonomy_version"),
                "geo_map_version": manifest.get("geo_map_version"),
                "row_counts": manifest.get("row_counts") or {},
                "coverage_summary": manifest.get("coverage_summary") or {},
                "validation_summary": manifest.get("validation_summary") or {},
                "warnings": list(manifest.get("warnings") or []),
            },
            "sources": enriched,
        }

    @app.post("/api/operator/refresh", status_code=202)
    def api_operator_refresh(payload: RefreshRequest) -> dict[str, Any]:
        import os

        if os.getenv("K_SERVICE"):
            raise HTTPException(403, "Refresh disabled on public endpoint")
        app_cfg = catalog.load_app_config()
        gate = app_cfg.get("gate_status") or {}
        gate_1_approved = bool(gate.get("gate_1_approved", False))
        live_enabled = bool(gate.get("live_ingestion_enabled", False))

        if not payload.synthetic_fixtures and (not gate_1_approved or not live_enabled):
            raise HTTPException(
                status_code=403,
                detail=(
                    "Gate 1 guard active: live API refresh is blocked until maintainer approves Gate 1 "
                    "and sets gate_1_approved=true and live_ingestion_enabled=true in config/app.yaml. "
                    "Pass synthetic_fixtures=true for safe offline demo refresh."
                ),
            )

        orchestrator = RefreshOrchestrator(
            data_dir=resolved_data,
            backups_dir=resolved_backups,
            config_path=root / "config" / "app.yaml",
            fixtures_dir=root / "tests" / "fixtures",
            job_registry=job_registry,
        )
        jid = f"job_{uuid.uuid4().hex[:12]}"
        initial_job = JobStatus(
            job_id=jid,
            status="queued",
            is_synthetic=payload.synthetic_fixtures,
        )
        job_registry.register(initial_job)

        def _worker() -> None:
            try:
                fetcher = None
                if not payload.synthetic_fixtures:
                    from memory_intel.ingestion.fetcher_service import build_source_fetcher

                    fetcher = build_source_fetcher(
                        config_path=root / "config" / "app.yaml",
                        sources_dir=root / "config" / "sources",
                        raw_dir=resolved_data / "raw",
                        vintage_id=getattr(payload, "vintage_id", None),
                    )
                orchestrator.run_refresh(
                    synthetic_fixtures=payload.synthetic_fixtures,
                    sources=payload.sources,
                    source_fetcher=fetcher,
                    actor="api_operator",
                    job_id=jid,
                )
            finally:
                snapshot_reader.invalidate()

        thread = threading.Thread(target=_worker, name=f"refresh-{jid}", daemon=True)
        thread.start()

        return {
            "accepted": True,
            "job_id": jid,
            "status": initial_job.status,
            "is_synthetic": initial_job.is_synthetic,
            "poll_url": f"/api/operator/refresh/{jid}",
        }

    @app.get("/api/operator/refresh/{job_id}")
    def api_operator_refresh_status(job_id: str) -> dict[str, Any]:
        if not _JOB_ID_RE.match(job_id):
            raise HTTPException(status_code=400, detail=f"Invalid job_id format: {job_id!r}")
        job = job_registry.get(job_id)
        if job is not None:
            return job.to_dict()
        # Fallback to persisted JSON status file on disk (safe basename only)
        status_file = (resolved_data / "audit" / "refresh_jobs" / f"{job_id}.json").resolve()
        jobs_root = (resolved_data / "audit" / "refresh_jobs").resolve()
        if status_file.is_relative_to(jobs_root) and status_file.is_file():
            return json.loads(status_file.read_text(encoding="utf-8"))
        raise HTTPException(status_code=404, detail=f"Refresh job not found: {job_id}")

    @lru_cache(maxsize=1)
    def world_asset(mtime_ns: int) -> _CompressedJSON:
        return _CompressedJSON(geojson_path.read_bytes())

    @app.get("/api/geo/world")
    def api_geo_world(request: Request) -> Response:
        if not geojson_path.is_file():
            raise HTTPException(status_code=404, detail="Natural Earth GeoJSON asset not found")
        response = world_asset(geojson_path.stat().st_mtime_ns).response(request, "application/geo+json")
        response.headers["Cache-Control"] = "public, max-age=86400"
        return response

    # ------------------------------------------------------------------
    # Static frontend & SPA fallback
    # ------------------------------------------------------------------

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API endpoint not found")

        dist_root = resolved_dist.resolve()
        index_html = dist_root / "index.html"

        if full_path and full_path != "/":
            if "\x00" in full_path or ".." in Path(full_path.replace("\\", "/")).parts:
                raise HTTPException(status_code=400, detail="Invalid path")
            candidate = (dist_root / full_path).resolve()
            if not candidate.is_relative_to(dist_root):
                raise HTTPException(status_code=400, detail="Invalid path")
            if candidate.is_file():
                headers = (
                    {"Cache-Control": "public, max-age=31536000, immutable"}
                    if re.fullmatch(r"assets/(?:flags/)?[\w.-]+-[\w-]{8}\.(js|css|svg)", full_path) else
                    {"Cache-Control": "no-cache"}
                )
                return FileResponse(candidate, headers=headers)

        if index_html.is_file():
            return FileResponse(index_html, media_type="text/html; charset=utf-8",
                                headers={"Cache-Control": "no-cache"})

        return HTMLResponse(
            content=(
                "<html><body style='font-family:system-ui;padding:2rem'>"
                "<h1>Global Memory Industry Intelligence API</h1>"
                "<p>Frontend bundle (<code>frontend/dist/index.html</code>) not built yet. "
                "API is live at <code>/api/health</code>.</p>"
                "</body></html>"
            ),
            status_code=200,
        )

    return app


app = create_app()


def main() -> None:
    """Run the localhost-only FastAPI server bound strictly to 127.0.0.1:8000."""
    uvicorn.run(
        "memory_intel.api.app:app",
        host=DEFAULT_HOST,
        port=DEFAULT_PORT,
        reload=False,
    )


if __name__ == "__main__":
    main()
