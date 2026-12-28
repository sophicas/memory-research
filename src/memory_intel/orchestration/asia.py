"""Local-only UN Comtrade preview ingestion for bilateral Asian memory trade.

The public Comtrade preview is intentionally used without a subscription key.  It
is limited to one month and one HS6 code per request, so this module keeps a
small, resumable cache of the official HTTP 200 responses and never fills a
missing month with a zero.  The resulting parquet is a separate ``data/asia``
artifact and is not part of the active snapshot.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from memory_intel.ingestion.raw_writer import RawArtifactWriter

PREVIEW_URL = "https://comtradeapi.un.org/public/v1/preview/C/M/HS"
AVAILABILITY_URL = "https://comtradeapi.un.org/public/v1/getDA/C/M/HS"
SOURCE_ID = "trade_un_comtrade"
ASIA_REPORTERS: dict[str, int] = {
    "HK": 344,
    "JP": 392,
    "KR": 410,
    "MY": 458,
    "SG": 702,
    "TH": 764,
}
# Additional reporters for global bilateral comparisons. China is omitted
# because this project keeps GACC/blocked China sources out of the ingestion
# path until a separate source review is approved.
GLOBAL_REPORTERS: dict[str, int] = {
    **ASIA_REPORTERS,
    "AU": 36,
    "CA": 124,
    "IN": 356,
    "MX": 484,
    "NZ": 554,
    "TW": 158,
    "US": 842,
    "VN": 704,
}
PRODUCTS = ("854232", "852351", "847330")
FLOW_TO_NAME = {"M": "import", "X": "export"}
REVISION = {"H6": "HS2022", "H5": "HS2017", "H4": "HS2012", "H3": "HS2007"}
_VINTAGE_RE = re.compile(r"^v\d{8}_\d{6}$")


def _iso_maps() -> tuple[dict[str, str], dict[str, str]]:
    """Load ISO mappings without making a source-specific classification guess."""
    path = Path(__file__).resolve().parents[3] / "config" / "geography" / "iso3166.json"
    try:
        two_to_three = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        two_to_three = {"HK": "HKG", "JP": "JPN", "KR": "KOR", "MY": "MYS", "SG": "SGP", "TH": "THA"}
    return {str(k).upper(): str(v).upper() for k, v in two_to_three.items()}, {
        str(v).upper(): str(k).upper() for k, v in two_to_three.items()
    }


def _periods(start: str, end: str) -> list[str]:
    start_y, start_m = (int(x) for x in start.split("-"))
    end_y, end_m = (int(x) for x in end.split("-"))
    out: list[str] = []
    year, month = start_y, start_m
    while (year, month) <= (end_y, end_m):
        out.append(f"{year:04d}{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    return out


def _number(value: Any) -> float | None:
    try:
        if value in (None, "", "null"):
            return None
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result else None


def _http_json(session: requests.Session, url: str, params: dict[str, Any], *, attempts: int = 3) -> tuple[dict[str, Any], requests.Response]:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            # The public gateway occasionally closes keep-alive sockets with an
            # SSL EOF.  A short-lived HTTP connection is slower but repeatable.
            response = session.get(url, params=params, timeout=60, headers={"Accept": "application/json", "Connection": "close"})
            if response.status_code == 200:
                body = response.json()
                if not isinstance(body, dict) or body.get("error"):
                    raise RuntimeError(f"Comtrade returned error: {body.get('error') if isinstance(body, dict) else body}")
                return body, response
            if response.status_code not in {429, 500, 502, 503, 504}:
                response.raise_for_status()
            last = RuntimeError(f"Comtrade HTTP {response.status_code}")
        except (requests.RequestException, ValueError, RuntimeError) as exc:
            last = exc
        if attempt + 1 < attempts:
            time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"Comtrade request failed after {attempts} attempts: {last}")


def _availability(session: requests.Session, reporters: Iterable[str], periods: Iterable[str], writer: RawArtifactWriter, vintage: str) -> tuple[set[tuple[str, str]], list[dict[str, Any]]]:
    codes = ",".join(str(GLOBAL_REPORTERS[r]) for r in reporters)
    params = {"reporterCode": codes, "period": ",".join(periods)}
    raw_path = writer.base_dir / SOURCE_ID / vintage / "availability.json"
    meta_path = raw_path.with_name(raw_path.name + ".meta.json")
    if raw_path.exists() and meta_path.exists():
        payload = raw_path.read_bytes()
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if hashlib.sha256(payload).hexdigest() != meta.get("sha256"):
            raise RuntimeError(f"Existing Comtrade availability artifact failed checksum: {raw_path}")
        body = json.loads(payload.decode("utf-8"))
    else:
        body, response = _http_json(session, AVAILABILITY_URL, params)
        ref = writer.write(source_id=SOURCE_ID, vintage=vintage, artifact_id="availability", ext="json", payload=response.content, url=AVAILABILITY_URL, params=params, http_status=200, content_type=response.headers.get("content-type"), retrieved_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
    available: set[tuple[str, str]] = set()
    by_code = {v: k for k, v in GLOBAL_REPORTERS.items()}
    rows: list[dict[str, Any]] = []
    for item in body.get("data", []):
        reporter = by_code.get(int(item.get("reporterCode", -1)))
        period = str(item.get("period", ""))
        if reporter and period:
            available.add((reporter, period))
            rows.append({k: item.get(k) for k in ("datasetCode", "reporterISO", "period", "classificationCode", "totalRecords", "firstReleased", "lastReleased", "datasetChecksum")})
    return available, [{"path": str(raw_path), "metadata": str(meta_path), "rows": rows}]


def _normalise(item: dict[str, Any], *, reporter: str, hs6: str, period: str, iso3_to_2: dict[str, str]) -> dict[str, Any] | None:
    flow_code = str(item.get("flowCode", ""))
    partner_iso = str(item.get("partnerISO") or "").upper()
    partner = iso3_to_2.get(partner_iso)
    partner_code = int(item.get("partnerCode", -1)) if str(item.get("partnerCode", "")).lstrip("-").isdigit() else -1
    # W00 is World, S19/QZ are UN aggregate areas.  They are useful diagnostics
    # but cannot be used as bilateral country links or denominators here.
    if flow_code not in FLOW_TO_NAME or not partner or partner_code in {0, 999}:
        return None
    value = _number(item.get("primaryValue"))
    if value is None:
        return None
    kg = _number(item.get("netWgt"))
    return {
        "month": f"{period[:4]}-{period[4:6]}",
        "reporter": reporter,
        "partner": partner,
        "partner_code": partner_code,
        "hs6": hs6,
        "flow": FLOW_TO_NAME[flow_code],
        "revision": REVISION.get(str(item.get("classificationCode", "")), str(item.get("classificationCode", "")) or "UNKNOWN"),
        "usd": value,
        "kg": kg if kg is not None and kg > 0 else None,
        "kg_estimated": bool(item.get("isNetWgtEstimated", False)),
        "qty": _number(item.get("qty")),
        "qty_unit": item.get("qtyUnitAbbr"),
        "reported": bool(item.get("isReported", False)),
        "aggregate": bool(item.get("isAggregate", False)),
        "source": SOURCE_ID,
        "source_url": PREVIEW_URL,
        "classification_code": item.get("classificationCode"),
        "partner_iso3": partner_iso,
        "publication_period": period,
    }


def build_asia(root: Path, *, start: str = "2017-01", end: str = "2026-10", reporters: Iterable[str] = ASIA_REPORTERS, products: Iterable[str] = ("854232",), vintage: str | None = None, sleep_s: float = 1.2, max_calls: int | None = None) -> dict[str, Any]:
    """Fetch a bounded keyless Comtrade panel and return its manifest.

    Existing raw artifacts for ``vintage`` are reused after checksum validation,
    making interrupted pulls resumable.  A fresh UTC vintage is generated by
    default.  Only successful HTTP 200 responses are admitted.
    """
    root = Path(root)
    reporters = tuple(dict.fromkeys(str(r).upper() for r in reporters))
    products = tuple(dict.fromkeys(str(p) for p in products))
    if any(r not in GLOBAL_REPORTERS for r in reporters):
        raise ValueError(f"Unsupported reporter: {sorted(set(reporters) - set(GLOBAL_REPORTERS))}")
    if any(not re.fullmatch(r"\d{6}", p) for p in products):
        raise ValueError("Products must be HS6 strings")
    vintage = vintage or datetime.now(UTC).strftime("v%Y%m%d_%H%M%S")
    if not _VINTAGE_RE.fullmatch(vintage):
        raise ValueError("vintage must match vYYYYMMDD_HHMMSS")
    folder = root / "asia" / vintage
    folder.mkdir(parents=True, exist_ok=True)
    writer = RawArtifactWriter(root / "raw")
    periods = _periods(start, end)
    session = requests.Session()
    available, availability_refs = _availability(session, reporters, periods, writer, vintage)
    _, iso3_to_2 = _iso_maps()
    rows: list[dict[str, Any]] = []
    requests_done = 0
    skipped = 0
    truncated: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    artifact_refs = list(availability_refs)
    for reporter in reporters:
        for period in periods:
            if (reporter, period) not in available:
                skipped += len(products)
                continue
            for hs6 in products:
                if max_calls is not None and requests_done >= max_calls:
                    break
                params = {"reporterCode": str(GLOBAL_REPORTERS[reporter]), "period": period, "cmdCode": hs6, "flowCode": "M,X", "includeDesc": "true", "maxRecords": "500"}
                artifact_id = f"preview_{reporter}_{period}_{hs6}"
                raw_path = root / "raw" / SOURCE_ID / vintage / f"{artifact_id}.json"
                meta_path = raw_path.with_name(raw_path.name + ".meta.json")
                if raw_path.exists() and meta_path.exists():
                    payload = raw_path.read_bytes()
                    body = json.loads(payload.decode("utf-8"))
                    artifact_refs.append({"path": str(raw_path), "metadata": str(meta_path)})
                else:
                    try:
                        body, response = _http_json(session, PREVIEW_URL, params)
                    except RuntimeError as exc:
                        # Keep the vintage usable for the successful requests.
                        # The failed key is explicit so a later --vintage rerun
                        # can fill it without implying a zero observation.
                        failures.append({"reporter": reporter, "period": period, "hs6": hs6, "error": str(exc)})
                        if sleep_s:
                            time.sleep(max(sleep_s, 2.0))
                        continue
                    ref = writer.write(source_id=SOURCE_ID, vintage=vintage, artifact_id=artifact_id, ext="json", payload=response.content, url=PREVIEW_URL, params=params, http_status=200, content_type=response.headers.get("content-type"), retrieved_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
                    artifact_refs.append({"path": str(ref.data_path), "metadata": str(ref.meta_path)})
                    requests_done += 1
                    if sleep_s:
                        time.sleep(sleep_s)
                if len(body.get("data", [])) >= 500 or int(body.get("count", 0) or 0) >= 500:
                    truncated.append({"reporter": reporter, "period": period, "hs6": hs6, "count": body.get("count")})
                for item in body.get("data", []):
                    normal = _normalise(item, reporter=reporter, hs6=hs6, period=period, iso3_to_2=iso3_to_2)
                    if normal:
                        rows.append(normal)
            if max_calls is not None and requests_done >= max_calls:
                break
        if max_calls is not None and requests_done >= max_calls:
            break
    frame = pd.DataFrame(rows)
    if not frame.empty:
        frame = frame.drop_duplicates(["month", "reporter", "partner", "hs6", "flow", "revision"], keep="first")
        frame = frame.sort_values(["month", "reporter", "hs6", "flow", "partner"]).reset_index(drop=True)
    frame.to_parquet(folder / "trade.parquet", index=False)
    manifest = {"vintage": vintage, "data_label": "REAL_PARTIAL", "is_synthetic": False, "source": SOURCE_ID, "source_url": PREVIEW_URL, "license_note": "UN Comtrade public preview. Local research artifact only; do not redistribute without UNSD permission.", "request": {"start": start, "end": end, "reporters": reporters, "products": products}, "rows": int(len(frame)), "requests": requests_done, "skipped_unavailable": skipped, "failed_requests": failures, "truncated_responses": truncated, "availability": availability_refs, "artifacts": artifact_refs, "columns": list(frame.columns), "coverage": [{"reporter": r, "hs6": p, "start": start, "end": end, "months_with_data": int(frame.loc[(frame.reporter == r) & (frame.hs6 == p), "month"].nunique())} for r in reporters for p in products]}
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def load_asia(root: Path) -> dict[str, Any]:
    """Load the explicitly promoted local ``data/asia`` vintage."""
    root = Path(root)
    pointer = root / "asia" / "active.txt"
    if not pointer.exists():
        return {"vintage": None, "data_label": "REAL_PARTIAL", "is_synthetic": False, "rows": 0, "coverage": [], "sources": []}
    vintage = pointer.read_text(encoding="ascii").strip()
    if not _VINTAGE_RE.fullmatch(vintage):
        raise ValueError("Invalid asia active pointer")
    folder = pointer.parent / vintage
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    frame = pd.read_parquet(folder / "trade.parquet")
    return {**manifest, "vintage": vintage, "rows": int(len(frame)), "path": str(folder / "trade.parquet"), "sources": manifest.get("availability", []) + manifest.get("artifacts", []) + [{"url": PREVIEW_URL, "metadata": str(folder / "manifest.json")}]}


def query_asia(root: Path, reporter: str, hs6: str, flow: str, partner: str = "") -> dict[str, Any]:
    """Return monthly values and latest/prior-year bilateral rankings."""
    loaded = load_asia(root)
    if not loaded.get("vintage"):
        return {"series": [], "partners": [], "metadata": loaded}
    frame = pd.read_parquet(loaded["path"])
    scoped = frame[(frame.reporter == reporter.upper()) & (frame.hs6 == hs6) & (frame.flow == flow.lower())].copy()
    if scoped.empty:
        return {"series": [], "partners": [], "metadata": loaded}
    total = scoped.groupby(["month", "revision"], as_index=False).usd.sum().rename(columns={"usd": "total"})
    selected = scoped if not partner else scoped[scoped.partner == partner.upper()]
    values = selected.groupby(["month", "revision"], as_index=False).usd.sum().rename(columns={"usd": "value_usd"})
    kg = selected[selected.kg.notna() & ~selected.kg_estimated].groupby(["month", "revision"], as_index=False)[["usd", "kg"]].sum()
    merged = values.merge(total, on=["month", "revision"], how="left").merge(kg, on=["month", "revision"], how="left", suffixes=("", "_kg"))
    series = [(str(r.month), str(r.revision), round(float(r.value_usd), 2), round(float(r.value_usd) * 100 / float(r.total), 2) if r.total else 0.0, round(float(r.usd) / float(r.kg), 2) if pd.notna(r.kg) and r.kg else None) for r in merged.itertuples()]
    latest = str(max(scoped.month)); prior = f"{int(latest[:4])-1}{latest[4:]}"
    latest_values = scoped[scoped.month == latest].groupby("partner", as_index=False).usd.sum().rename(columns={"usd": "latest"})
    prior_values = scoped[scoped.month == prior].groupby("partner", as_index=False).usd.sum().rename(columns={"usd": "prior"})
    rankings = latest_values.merge(prior_values, on="partner", how="outer").fillna(0).sort_values("latest", ascending=False)
    return {"series": series, "partners": [(str(r.partner), round(float(r.latest), 2), round(float(r.prior), 2)) for r in rankings.itertuples()], "metadata": loaded}
