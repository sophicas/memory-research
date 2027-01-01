"""Private pre-2022 CN8 evidence with same-response HS6 controls. No active pointer."""
from collections import Counter, defaultdict
import csv
from datetime import UTC, datetime
from decimal import Decimal
from functools import partial
import hashlib
import io
import json
from pathlib import Path
import sys

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from scripts.watch_publications import fetch
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.history import (
    COMEXT, ECB, REPORTERS, SUBCODES, parse_panel, separate_historical_groups,
)

PARENT = "854232"
# CN 2008 schedule, OJ 02014R0374-20141102 p. 952. Request the union
# and keep native labels/year rather than projecting 2022 types backwards.
CODES = [PARENT, "85423210", *SUBCODES]


def reconcile(rows, months):
    groups = defaultdict(dict)
    observed = defaultdict(Counter)
    for row in rows:
        month, code = row["month"], row["hs6"]
        if month not in months or code not in CODES or row["reporter"] not in REPORTERS:
            raise ValueError("Unexpected CN dimension")
        key = month, row["reporter"], row["partner"], row["flow"]
        if code in groups[key]:
            raise ValueError("Duplicate CN observation")
        groups[key][code] = Decimal(str(row["euros"]))
        observed[month][code] += 1
    checks = defaultdict(Counter)
    for (month, reporter, partner, flow), values in groups.items():
        total = values.pop(PARENT, None)
        if total is None:
            state = "missing_parent"
        elif not values:
            state = "missing_detail"
        elif sum(values.values()) > total:
            state = "excess"
        elif sum(values.values()) < total:
            state = "partial"
        else:
            state = "exact"
        checks[month][state] += 1
    if any(not observed[m][PARENT] or len(observed[m]) < 2 for m in months):
        raise ValueError("Entire HS6 or CN8 month missing")
    return [dict(month=m, codes=dict(observed[m]), checks=dict(checks[m]),
                 absent_reporters=sorted(set(REPORTERS) - {
                     r["reporter"] for r in rows if r["month"] == m and r["hs6"] == PARENT}))
            for m in months]


def collect(root, adapter, get, first, last):
    if not 2010 <= first <= last < 2022:
        raise ValueError("Expected historical CN window")
    months = [f"{y}-{m:02d}" for y in range(first, last+1) for m in range(1, 13)]
    root.mkdir()
    raw = get(ECB, dict(startPeriod=months[0], endPeriod=months[-1], format="csvdata"))
    rates = {}
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        if row["TIME_PERIOD"] in rates:
            raise ValueError("Duplicate ECB rate")
        rates[row["TIME_PERIOD"]] = float(row["OBS_VALUE"])
    if set(months) != set(rates):
        raise ValueError("ECB coverage mismatch")
    report = dict(status="research_only", retrieved=datetime.now(UTC).isoformat(),
                  ecb_sha256=hashlib.sha256(raw).hexdigest(), sources=[], periods=[],
                  historical_groups=[], files={}, rows=0)
    # Bound the JSON-stat cube to a single reporting month.
    for month in months:
        window = [month]
        # A full 27-reporter x 12-code x 3-indicator cube returns HTTP 413.
        # Keep each reporter's parent and every child in the same response.
        rows = []
        for offset in range(0, len(REPORTERS), 14):
            reporters = REPORTERS[offset:offset+14]
            params = dict(product=CODES, reporter=reporters, freq="M", time=window,
                          indicators=["VALUE_IN_EUROS", "QUANTITY_IN_100KG", "SUPPLEMENTARY_QUANTITY"], lang="en")
            raw = get(adapter.base_url, params)
            body = json.loads(raw)
            labels = body["dimension"]["product"]["category"]["label"]
            batch = list(parse_panel(adapter.parse(raw), rates))
            if not batch or any(r["reporter"] not in reporters or not labels.get(r["hs6"]) for r in batch):
                raise ValueError("Unexpected Eurostat reporter or product label")
            rows.extend(batch)
            report["sources"].append(dict(months=window, reporters=reporters, updated=body.get("updated"),
                                          labels=labels, sha256=hashlib.sha256(raw).hexdigest()))
        report["periods"].extend(reconcile(rows, window))
        records = separate_historical_groups(rows, root, window[0], report)
        for name, parent in (("control", True), ("detail", False)):
            subset = [dict(r, cn_year=int(r["month"][:4])) for r in records if (r["hs6"] == PARENT) == parent]
            if not parent:
                for r in subset:
                    r["cn8"] = r.pop("hs6")
            path = root / f"{name}_{window[0]}.parquet"
            pq.write_table(pa.Table.from_pylist(subset), path, compression="zstd")
            if pq.read_table(path).to_pylist() != subset:
                raise ValueError("CN8 round trip failed")
            report["files"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            report["rows"] += len(subset)
        print(window[0], len(rows), flush=True)
    totals = Counter()
    for p in report["periods"]:
        totals.update(p["checks"])
    report["totals"] = dict(totals)
    (root / "manifest.json").write_text(json.dumps(report), encoding="utf8")
    print("CN checks", dict(totals), "months", len(months), "rows", report["rows"])
    return report


if __name__ == "__main__":
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if any(registry.get_source_config(s).is_blocked for s in (COMEXT, "fx_ecb")):
        raise PermissionError("Source disabled")
    def log_status(response):
        if response.status_code != 200:
            print("CN source", response.request.url.host, "HTTP", response.status_code, flush=True)

    with httpx.Client(timeout=120, follow_redirects=True, event_hooks={"response": [log_status]}) as client:
        collect(Path("cn-private"), registry.create_adapter(COMEXT), partial(fetch, client),
                int(sys.argv[1]), int(sys.argv[2]))
