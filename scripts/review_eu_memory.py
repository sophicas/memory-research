"""Independent monthly EU import check for disputed US and Japanese exports.

The parent and each observed child stay separate. Equality checks published
amounts only and cannot prove that a missing product had zero trade.
"""
import csv
import hashlib
import io
import json
import math
from datetime import UTC, datetime
from pathlib import Path

import httpx

from scripts.review_comext_gaps import decode
from scripts.watch_publications import COMEXT, REPORTERS, build_default_registry, fetch
from memory_intel.ingestion.base import check_global_gate
from memory_intel.orchestration.history import ECB, SUBCODES


def rates(raw, months):
    result = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        period = row["TIME_PERIOD"]
        value = float(row["OBS_VALUE"])
        if (period in result or not math.isfinite(value) or value <= 0 or
                (row["FREQ"], row["CURRENCY"], row["CURRENCY_DENOM"]) != ("M", "USD", "EUR")):
            raise ValueError("Invalid ECB monthly EUR/USD observation")
        result[period] = value
    if set(result) != set(months):
        raise ValueError("Missing or unexpected ECB month")
    return result


def inspect_imports(get, partner, months, fx, reporters=REPORTERS):
    # CN 85423210 preceded the 2017 split. Keep the historical line distinct.
    # https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32013R0936
    if not months or len({m[:4] for m in months}) != 1:
        raise ValueError("Check one CN year at a time")
    codes = SUBCODES if months[0] >= "2017-01" else [
        "85423210", *(code for code in SUBCODES if code not in {"85423211", "85423219"})]
    query = dict(product=["854232", *codes], freq=["M"], indicators=["VALUE_IN_EUROS"],
                 flow=["1"], partner=[partner], reporter=reporters, time=months)
    raw = get(query)
    payload = json.loads(raw)
    values, flags = decode(payload, query)
    labels = payload["dimension"]["product"]["category"].get("label", {})
    rows = []
    for reporter in reporters:
        for month in months:
            cells = values[reporter, month]
            parent = cells.get((partner, "854232"))
            children = {code: cells[partner, code] for code in codes if (partner, code) in cells}
            total = sum(children.values()) if children else None
            if parent is None:
                status = "parent_missing" if children else "no_values"
            elif total is None:
                status = "no_detail"
            elif total == parent:
                status = "equal"
            else:
                status = "exceeds" if total > parent else "partial"
            rows.append(dict(origin=partner, destination=reporter, month=month, parent_eur=parent,
                             children_eur=children, status=status, flags=sorted(flags[reporter, month]),
                             usd_per_eur=fx[month], parent_usd=None if parent is None else parent * fx[month]))
    return dict(query=query, sha256=hashlib.sha256(raw).hexdigest(), labels=labels, rows=rows)


def main():
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    adapter = registry.create_adapter(COMEXT)
    if adapter.config.is_blocked or registry.get_source_config("fx_ecb").is_blocked:
        raise PermissionError("Official checks disabled")
    months = [f"{y}-{m:02}" for y in range(2013, 2022) for m in range(1, 13)]
    output = Path("eu-memory-review")
    output.mkdir(exist_ok=False)
    with httpx.Client(timeout=100) as client:
        params = dict(startPeriod=months[0], endPeriod=months[-1], format="csvdata")
        raw = fetch(client, ECB, params)
        fx = rates(raw, months)
        def get(query):
            return fetch(client, adapter.base_url, dict(query, lang="en"))
        conflicts = 0
        for partner, first in [("JP", 2017), ("US", 2013)]:
            for year in range(first, 2022):
                periods = [m for m in months if m.startswith(str(year))]
                report = inspect_imports(get, partner, periods, fx)
                report.update(checked=datetime.now(UTC).isoformat(), dataset="DS-045409",
                              fx_sha256=hashlib.sha256(raw).hexdigest(), fx_query=params)
                (output / f"{partner}-{year}.json").write_text(json.dumps(report), encoding="utf8")
                bad = sum(r["status"] in {"exceeds", "parent_missing"} for r in report["rows"])
                conflicts += bad
                print(partner, year, "inconsistent sums", bad, flush=True)
        if conflicts:
            raise ValueError("Review child values exceeding or lacking a parent")


if __name__ == "__main__":
    main()
