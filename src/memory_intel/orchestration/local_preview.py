"""Validate a frozen set of local preview responses without promoting them."""
import hashlib
import json
import math
import re
from pathlib import Path

from .asia import GLOBAL_REPORTERS, SOURCE_ID, _iso_maps, _normalise


def read_preview(root: Path, vintage: str):
    if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", vintage):
        raise ValueError("Invalid preview vintage")
    folder = root / "raw" / SOURCE_ID / vintage
    iso2, iso3 = _iso_maps()
    records = []
    coverage = {}
    for sidecar in sorted(folder.glob("preview_*_854232.json.meta.json")):
        match = re.fullmatch(r"preview_([A-Z]{2})_(20[0-9]{2}(?:0[1-9]|1[0-2]))_854232.json.meta.json", sidecar.name)
        if not match:
            raise ValueError("Invalid preview file name")
        reporter, period = match.groups()
        if reporter not in {"US", "KR", "JP", "MY", "HK", "TH", "SG", "VN"}:
            continue
        meta = json.loads(sidecar.read_text(encoding="utf8"))
        path = sidecar.with_suffix("").with_suffix("")
        raw = path.read_bytes()
        if (meta["source_id"] != SOURCE_ID or meta["vintage"] != vintage
                or meta["artifact_id"] != path.stem or meta["http_status"] != 200
                or meta["is_synthetic"] is not False or meta["byte_length"] != len(raw)
                or meta["sha256"] != hashlib.sha256(raw).hexdigest()):
            raise ValueError(f"Invalid preview provenance for {path.stem}")
        payload = json.loads(raw)
        items = payload["data"]
        if not items or len(items) >= 500 or int(payload["count"]) != len(items):
            continue
        start = len(records)
        for item in items:
            if (item["reporterISO"] != iso2[reporter] or item["reporterCode"] != GLOBAL_REPORTERS[reporter]
                    or str(item["period"]) != period or item["cmdCode"] != "854232"
                    or item["freqCode"] != "M" or item["typeCode"] != "C"
                    or item["flowCode"] not in {"X", "M"} or item["aggrLevel"] != 6
                    or item["partner2Code"] != 0 or item["motCode"] != 0 or item["customsCode"] != "C00"):
                raise ValueError(f"Unexpected preview dimensions for {path.stem}")
            if item["isAggregate"] or not item["isReported"] or not item["isOriginalClassification"]:
                continue
            row = _normalise(item, reporter=reporter, hs6="854232", period=period, iso3_to_2=iso3)
            if row is None or row["partner_bucket"] != "bilateral" or row["partner"] == reporter:
                continue
            if row["usd"] < 0 or not math.isfinite(row["usd"]):
                raise ValueError("Invalid preview value")
            if row["kg_estimated"]:
                row["kg"] = None
            basis = "fobvalue" if row["flow"] == "export" else "cifvalue"
            row["valuation"] = basis[:3].upper() if row["usd"] == item.get(basis) else "unspecified"
            records.append(row)
        if len(records) > start:
            coverage[reporter] = coverage.get(reporter, 0) + 1
    if not records:
        raise ValueError("No verified local preview rows")
    return records, coverage


def subscription_panel(root: Path, vintage: str):
    """Use the same loopback-only middleware as the older raw preview."""
    if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", vintage):
        raise ValueError("Invalid preview vintage")
    folder = root / "asia" / vintage
    manifest = folder / "manifest.json"
    if not manifest.is_file():
        return None
    meta = json.loads(manifest.read_text(encoding="utf8"))
    if not meta.get("local_only"):
        return None
    panel = folder / "panel_comtrade_monthly.parquet"
    if (meta["vintage"] != vintage or meta["source"] != SOURCE_ID or meta["is_synthetic"]
            or meta["panel_sha256"] != hashlib.sha256(panel.read_bytes()).hexdigest()):
        raise ValueError("Invalid subscription panel")
    return panel, {k: v["months"] for k, v in meta["coverage"].items()}
