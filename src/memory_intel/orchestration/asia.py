"""Subscription-based monthly Comtrade ingestion for local research only."""

from __future__ import annotations

import hashlib
import math
import os
import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import requests

from memory_intel.ingestion.raw_writer import RawArtifactWriter

PREVIEW_URL = "https://comtradeapi.un.org/public/v1/preview/C/M/HS"
DEFAULT_REPORTERS = ("JP", "MY", "US", "HK", "SG", "TH", "MX", "KR", "VN")
PROXIES = ("848620", "848690", "847150", "847180")
SOURCE_ID = "trade_un_comtrade"
ASIA_REPORTERS: dict[str, int] = {
    "HK": 344,
    "JP": 392,
    "KR": 410,
    "MY": 458,
    "SG": 702,
    "TH": 764,
}
# UN reporter 156 is separate from the GACC portal.
GLOBAL_REPORTERS: dict[str, int] = {
    **ASIA_REPORTERS,
    "CN": 156,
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
    return result if math.isfinite(result) else None


def _normalise(
    item: dict[str, Any], *, reporter: str, hs6: str, period: str, iso3_to_2: dict[str, str]
) -> dict[str, Any] | None:
    flow_code = str(item.get("flowCode", ""))
    partner_iso = str(item.get("partnerISO") or "").upper()
    partner = iso3_to_2.get(partner_iso)
    partner_code = (
        int(item.get("partnerCode", -1))
        if str(item.get("partnerCode", "")).lstrip("-").isdigit()
        else -1
    )
    if partner_code == 490 or partner_iso == "S19":
        partner = "S19"
    elif partner_code == 899 or partner_iso == "_X":
        partner = "_X"
    # W00 is World, S19/QZ are UN aggregate areas.  They are useful diagnostics
    # but cannot be used as bilateral country links or denominators here.
    if flow_code not in FLOW_TO_NAME or not partner or partner_code in {-1, 0, 999}:
        return None
    value = _number(item.get("primaryValue"))
    if value is None:
        return None
    kg = _number(item.get("netWgt"))
    basis = "fobvalue" if flow_code == "X" else "cifvalue"
    return {
        "source_id": SOURCE_ID,
        "euros": None,
        "re_export_flag": "unspecified",
        "valuation": basis[:3].upper() if _number(item.get(basis)) == value else "unspecified",
        "partner_bucket": {"S19": "other_asia_nes", "_X": "confidential"}.get(partner, "bilateral"),
        "month": f"{period[:4]}-{period[4:6]}",
        "reporter": reporter,
        "partner": partner,
        "partner_code": partner_code,
        "hs6": hs6,
        "flow": FLOW_TO_NAME[flow_code],
        "revision": REVISION.get(
            str(item.get("classificationCode", "")), str(item.get("classificationCode", "")) or "UNKNOWN"
        ),
        "usd": value,
        "kg": kg if not item.get("isNetWgtEstimated") and kg is not None and kg > 0 else None,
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


def reconcile(items, reporter, periods, products, url, audit=None):
    """Compare each reported World cell with disjoint bilateral and flagged cells."""
    _, iso = _iso_maps()
    totals, world, rows, seen = {}, {}, [], set()
    for item in items:
        period, code = str(item["period"]), item["cmdCode"]
        if (
            item["reporterCode"] != GLOBAL_REPORTERS[reporter]
            or period not in periods
            or code not in products
            or item["freqCode"] != "M"
            or item["typeCode"] != "C"
        ):
            raise ValueError("Unexpected Comtrade response dimensions")
        if (
            item.get("partner2Code") != 0
            or item.get("motCode") != 0
            or item.get("customsCode") != "C00"
            or item.get("aggrLevel") != 6
            or item.get("flowCode") not in FLOW_TO_NAME
            or item.get("isOriginalClassification") is not True
        ):
            continue
        key = period, code, item["flowCode"]
        value = _number(item.get("primaryValue"))
        if item.get("partnerCode") == 0:
            if key in world or value is None or value < 0:
                raise ValueError(f"Invalid World row {key}")
            world[key] = value
            continue
        if item.get("isAggregate") is not False or item.get("isReported") is not True:
            continue
        row = _normalise(item, reporter=reporter, hs6=code, period=period, iso3_to_2=iso)
        if row is None or value < 0 or row["partner"] == reporter:
            raise ValueError(f"Invalid or unmapped partner {item.get('partnerCode')} at {key}")
        identity = (*key, row["partner"])
        if identity in seen:
            raise ValueError(f"Duplicate declaration {identity}")
        seen.add(identity)
        totals[key] = totals.get(key, 0) + value
        row["source_url"] = url
        rows.append(row)
    for key in totals.keys() | world.keys():
        if key not in totals or key not in world or abs(totals[key] - world[key]) > 0.01 * world[key]:
            raise ValueError(f"World reconciliation failed for {reporter} {key}")
    if audit is not None:
        audit.extend(
            dict(
                reporter=reporter,
                month=k[0][:4] + "-" + k[0][4:],
                hs6=k[1],
                flow=FLOW_TO_NAME[k[2]],
                world=value,
            )
            for k, value in world.items()
        )
    return rows


def build_asia(
    root: Path,
    *,
    start="2017-01",
    end="2026-10",
    reporters=DEFAULT_REPORTERS,
    products=PRODUCTS + PROXIES,
    vintage=None,
    sleep_s=1.2,
    max_calls=500,
):
    """Stage reconciled data without promoting it. Resume only matching verified requests."""
    from dotenv import load_dotenv
    from memory_intel.ingestion.registry import build_default_registry
    from memory_intel.ingestion.base import check_global_gate

    if os.getenv("K_SERVICE"):
        raise ValueError("Comtrade research is local only")
    load_dotenv(Path(__file__).resolve().parents[3] / ".env", interpolate=False)
    registry = build_default_registry()
    check_global_gate(registry.app_config, source_id=SOURCE_ID)
    adapter = registry.create_adapter(SOURCE_ID)
    if adapter.config.is_blocked or any(
        adapter.config.rights_items.get(k) != "permitted" for k in ("automated_access", "local_storage")
    ):
        raise ValueError("Local API access is restricted")
    if not os.getenv("UN_COMTRADE_API_KEY", "").strip():
        raise ValueError("UN_COMTRADE_API_KEY required")
    if not all(re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", x) for x in (start, end)) or start > end:
        raise ValueError("Invalid monthly window")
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
    if not reporters or not products or (folder / "manifest.json").exists():
        raise ValueError("Empty request or finished vintage")
    rows, refs, truncated, audit = [], [], [], []
    calls = 0

    def pull(reporter, window, codes):
        nonlocal calls
        url, params, headers = adapter.build_request(
            reporter_code=str(GLOBAL_REPORTERS[reporter]),
            period=",".join(window),
            cmd_code=",".join(codes),
            flow_code="M,X",
        )
        params["maxRecords"] = "100000"
        params["includeDesc"] = "true"
        key = f"sub_{reporter}_{window[0]}_{window[-1]}_{'_'.join(codes)}"
        path = root / "raw" / SOURCE_ID / vintage / (key + ".json")
        if path.exists():
            payload = path.read_bytes()
            meta = json.loads(Path(str(path) + ".meta.json").read_text(encoding="utf8"))
            if (
                meta["url"] != url
                or meta["params"] != params
                or meta["http_status"] != 200
                or meta["is_synthetic"]
                or hashlib.sha256(payload).hexdigest() != meta["sha256"]
            ):
                raise ValueError(f"Invalid cached response {key}")
        else:
            response = None
            for attempt in range(2):
                if calls >= min(500, max_calls if max_calls is not None else 500):
                    raise RuntimeError(f"Call limit reached. Resume with --vintage {vintage}")
                if calls and sleep_s:
                    time.sleep(sleep_s)
                calls += 1
                try:
                    req_headers = {**headers, "Connection": "close"}
                    response = session.get(
                        url, params=params, headers=req_headers, timeout=120, allow_redirects=False
                    )
                    if response.status_code in {429, 500, 502, 503, 504} and attempt == 0:
                        time.sleep(3.0)
                        continue
                    break
                except (requests.exceptions.ReadTimeout, requests.exceptions.ConnectionError):
                    if attempt == 0:
                        time.sleep(2.0)
                        continue
                    if len(window) > 1:
                        size = 4 if len(window) > 4 else 1
                        for idx in range(0, len(window), size):
                            pull(reporter, window[idx : idx + size], codes)
                        return
                    raise
            if response is None or response.status_code != 200:
                code = response.status_code if response is not None else "TIMEOUT"
                raise RuntimeError(f"Comtrade HTTP {code} for {key}")
            payload = response.content
            if headers["Ocp-Apim-Subscription-Key"].encode() in payload:
                raise ValueError("Rejected credential echo")
            json.loads(payload)
            writer.write(
                source_id=SOURCE_ID,
                vintage=vintage,
                artifact_id=key,
                ext="json",
                payload=payload,
                url=url,
                params=params,
                http_status=200,
                content_type="application/json",
            )
        body = json.loads(payload)
        items = body["data"]
        refs.append({"path": str(path), "metadata": str(path) + ".meta.json"})
        if max(int(body["count"]), len(items)) >= 100000:
            truncated.append(key)
            if len(window) == 1:
                raise ValueError(f"Truncated monthly response {key}")
            size = 4 if len(window) > 4 else 1
            for i in range(0, len(window), size):
                pull(reporter, window[i : i + size], codes)
        elif int(body["count"]) != len(items):
            raise ValueError(f"Response count mismatch {key}")
        else:
            rows.extend(reconcile(items, reporter, window, codes, url, audit))

    with requests.Session() as session:
        for reporter in reporters:
            for i in range(0, len(periods), 12):
                for group in (
                    tuple(c for c in products if c not in PROXIES),
                    tuple(c for c in products if c in PROXIES),
                ):
                    for j in range(0, len(group), 5):
                        pull(reporter, periods[i : i + 12], group[j : j + 5])
    if not rows:
        raise ValueError("No reported declarations")
    frame = pd.DataFrame(rows)
    bilateral = frame[frame.partner_bucket == "bilateral"]
    if bilateral.empty:
        raise ValueError("No bilateral declarations")
    panel = folder / "panel_comtrade_monthly.parquet"
    bilateral.to_parquet(panel, index=False)
    frame[frame.partner_bucket != "bilateral"].to_parquet(folder / "flagged.parquet", index=False)
    pd.DataFrame(audit).to_parquet(folder / "world.parquet", index=False)
    coverage = {}
    for reporter in reporters:
        part = bilateral[bilateral.reporter == reporter]
        coverage[reporter] = dict(
            rows=len(part),
            months=int(part.month.nunique()),
            missing=sorted(set(periods) - set(part.publication_period)),
            kg_estimated_pct=float(part.kg_estimated.mean() * 100) if len(part) else None,
        )
    manifest = dict(
        vintage=vintage,
        data_label="REAL_PARTIAL",
        is_synthetic=False,
        source=SOURCE_ID,
        source_url=adapter.base_url + "/M/HS",
        local_only=True,
        start=start,
        end=end,
        products=products,
        coverage=coverage,
        artifacts=refs,
        rows=len(bilateral),
        flagged=len(frame) - len(bilateral),
        requests=calls,
        truncated_responses=truncated,
        panel_sha256=hashlib.sha256(panel.read_bytes()).hexdigest(),
    )
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    return manifest


def load_asia(root: Path) -> dict[str, Any]:
    """Load the explicitly promoted local ``data/asia`` vintage."""
    root = Path(root)
    pointer = root / "asia" / "active.txt"
    if not pointer.exists():
        return {
            "vintage": None,
            "data_label": "REAL_PARTIAL",
            "is_synthetic": False,
            "rows": 0,
            "coverage": [],
            "sources": [],
        }
    vintage = pointer.read_text(encoding="ascii").strip()
    if not _VINTAGE_RE.fullmatch(vintage):
        raise ValueError("Invalid asia active pointer")
    folder = pointer.parent / vintage
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    panel = folder / (
        "panel_comtrade_monthly.parquet" if manifest.get("local_only") else "trade.parquet"
    )
    frame = pd.read_parquet(panel)
    return {
        **manifest,
        "vintage": vintage,
        "rows": int(len(frame)),
        "path": str(panel),
        "sources": manifest.get("availability", [])
        + manifest.get("artifacts", [])
        + [{"url": manifest.get("source_url", PREVIEW_URL), "metadata": str(folder / "manifest.json")}],
    }


def query_asia(root: Path, reporter: str, hs6: str, flow: str, partner: str = "") -> dict[str, Any]:
    """Return monthly values and latest/prior-year bilateral rankings."""
    loaded = load_asia(root)
    if not loaded.get("vintage"):
        return {"series": [], "partners": [], "metadata": loaded}
    frame = pd.read_parquet(loaded["path"])
    scoped = frame[
        (frame.reporter == reporter.upper()) & (frame.hs6 == hs6) & (frame.flow == flow.lower())
    ].copy()
    if scoped.empty:
        return {"series": [], "partners": [], "metadata": loaded}
    total = (
        scoped.groupby(["month", "revision"], as_index=False).usd.sum().rename(columns={"usd": "total"})
    )
    selected = scoped if not partner else scoped[scoped.partner == partner.upper()]
    values = (
        selected.groupby(["month", "revision"], as_index=False)
        .usd.sum()
        .rename(columns={"usd": "value_usd"})
    )
    kg = (
        selected[selected.kg.notna() & ~selected.kg_estimated]
        .groupby(["month", "revision"], as_index=False)[["usd", "kg"]]
        .sum()
    )
    merged = values.merge(total, on=["month", "revision"], how="left").merge(
        kg, on=["month", "revision"], how="left", suffixes=("", "_kg")
    )
    series = [
        (
            str(r.month),
            str(r.revision),
            round(float(r.value_usd), 2),
            round(float(r.value_usd) * 100 / float(r.total), 2) if r.total else 0.0,
            round(float(r.usd) / float(r.kg), 2) if pd.notna(r.kg) and r.kg else None,
        )
        for r in merged.itertuples()
    ]
    latest = str(max(scoped.month))
    prior = f"{int(latest[:4]) - 1}{latest[4:]}"
    latest_values = (
        scoped[scoped.month == latest]
        .groupby("partner", as_index=False)
        .usd.sum()
        .rename(columns={"usd": "latest"})
    )
    prior_values = (
        scoped[scoped.month == prior]
        .groupby("partner", as_index=False)
        .usd.sum()
        .rename(columns={"usd": "prior"})
    )
    rankings = (
        latest_values.merge(prior_values, on="partner", how="outer")
        .fillna(0)
        .sort_values("latest", ascending=False)
    )
    return {
        "series": series,
        "partners": [
            (str(r.partner), round(float(r.latest), 2), round(float(r.prior), 2))
            for r in rankings.itertuples()
        ],
        "metadata": loaded,
    }
