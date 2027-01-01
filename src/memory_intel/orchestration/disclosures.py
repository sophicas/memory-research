"""Read-only company disclosure snapshot loader.

The loader never calls a network endpoint. ``refresh_disclosures.py`` is the
explicit acquisition command and writes only ``data/disclosures``. Every
record carries its source, retrieval timestamp, source vintage and currency.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
REQUIRED_RECORD_FIELDS = {
    "company", "company_id", "period", "basis", "metric", "unit", "value",
    "currency", "source", "url", "retrieved", "vintage", "source_date",
}
ALLOWED_BASES = {"month", "quarter", "ytd", "annual", "instant"}
ALLOWED_LABELS = {"REAL_PARTIAL", "UNAVAILABLE"}


def _blank(root: Path) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "vintage": None,
        "data_label": "UNAVAILABLE",
        "records": [],
        "coverage": [
            {"company": "Micron Technology", "company_id": "US:0723125", "source": "SEC EDGAR",
             "status": "key_required", "reason": "SEC_USER_AGENT is not configured", "record_count": 0},
            {"company": "Western Digital / Sandisk", "company_id": "US:0106040/2023554",
             "source": "SEC EDGAR", "status": "key_required",
             "reason": "SEC_USER_AGENT is not configured; WDC/Sandisk are separate after the 2025 flash spin-off",
             "record_count": 0},
            {"company": "Samsung Electronics", "company_id": "KR:00126380", "source": "Open DART",
             "status": "key_required", "reason": "KR_DART_API_KEY is not configured", "record_count": 0},
            {"company": "SK hynix", "company_id": "KR:00164779", "source": "Open DART",
             "status": "key_required", "reason": "KR_DART_API_KEY is not configured", "record_count": 0},
            {"company": "Kioxia Holdings", "company_id": "JP:E35948", "source": "EDINET",
             "status": "key_required", "reason": "JP_EDINET_API_KEY/document id is not configured", "record_count": 0},
        ],
    }


def _validate(obj: Any, root: Path) -> dict[str, Any]:
    if not isinstance(obj, dict) or obj.get("schema_version") != SCHEMA_VERSION:
        return _blank(root)
    if obj.get("data_label") not in ALLOWED_LABELS or not isinstance(obj.get("records"), list):
        return _blank(root)
    records: list[dict[str, Any]] = []
    for row in obj["records"]:
        if not isinstance(row, dict) or not REQUIRED_RECORD_FIELDS.issubset(row):
            continue
        if row["basis"] not in ALLOWED_BASES or not isinstance(row["value"], (int, float)):
            continue
        url = str(row["url"])
        if any(x in url.lower() for x in ("api_key", "apikey", "crtfc_key", "subscription-key", "token=")):
            continue
        if not url.startswith(("https://", "http://")):
            continue
        records.append(dict(row))
    out = dict(obj)
    out["records"] = records
    if not records:
        out["data_label"] = "UNAVAILABLE"
    out["coverage"] = [x for x in obj.get("coverage", []) if isinstance(x, dict)]
    return out


def load_disclosures(root: Path) -> dict[str, Any]:
    """Load latest validated disclosure snapshot under ``root``.

    ``root`` is the data directory, commonly ``Path("data")``. Missing,
    malformed or partially-written manifests fail closed to ``UNAVAILABLE``.
    """
    root = Path(root)
    pointer = root / "disclosures" / "active.json"
    if not pointer.exists():
        return _blank(root)
    try:
        obj = json.loads(pointer.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return _blank(root)
    return _validate(obj, root)


def merge_financials(context, disclosures):
    """Retain distinct evidence and prefer the disclosure chain for identical facts."""
    from .twse import canonical_income

    merged = {}
    for row in [*context, *disclosures]:
        row = canonical_income(row)
        key = tuple(row.get(field) for field in (
            "company_id", "company", "metric", "basis", "start", "period", "source",
            "scope", "currency", "unit", "value"))
        prior = merged.get(key)
        if prior is None or (row.get("source_date") or "") >= (prior.get("source_date") or ""):
            merged[key] = row
    return list(merged.values())
