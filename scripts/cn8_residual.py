"""Test the Eurostat XX extension against the retained import investigation list."""
from collections import Counter, defaultdict
import csv
from datetime import UTC, datetime
from decimal import Decimal
from functools import partial
import hashlib
import io
import json
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from scripts.watch_publications import COMEXT, fetch, build_default_registry
from scripts.stage_cn8 import months
from memory_intel.ingestion.base import check_global_gate
from memory_intel.orchestration.history import ECB, REPORTERS, SUBCODES, parse_panel

PARENT = "854232"
RESIDUAL = "854232XX"


def reconcile(rows):
    groups = defaultdict(dict)
    for row in rows:
        key = row["month"], row["reporter"], row["partner"]
        code = row["hs6"]
        if (row["flow"] != "import" or row["reporter"] not in REPORTERS
                or code not in [PARENT, RESIDUAL, *SUBCODES] or code in groups[key]):
            raise ValueError("Unexpected CN8 dimension or duplicate")
        groups[key][code] = row
    stats = Counter()
    verified = []
    for key, cells in groups.items():
        parent = cells.pop(PARENT, None)
        extra = cells.pop(RESIDUAL, None)
        if parent is None:
            stats["missing_parent"] += 1
            continue
        gap = Decimal(str(parent["euros"])) - sum(Decimal(str(r["euros"])) for r in cells.values())
        if extra is None:
            stats["exact_numeric" if cells and not gap else "unexplained"] += 1
        elif gap != Decimal(str(extra["euros"])):
            stats["xx_mismatch"] += 1
        else:
            # An explicitly reported XX zero can be the only child of a zero
            # declaration. With other children it closes no gap but is evidence.
            status = ("shortfall" if gap else "xx_zero_with_numeric") if cells else "missing_detail"
            stats[status] += 1
            item = dict(extra, cn8=RESIDUAL, case=status)
            del item["hs6"]
            verified.append(item)
    return stats, verified


def main():
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if any(registry.get_source_config(s).is_blocked for s in (COMEXT, "fx_ecb")):
        raise PermissionError("Source disabled")
    adapter = registry.create_adapter(COMEXT)
    dates = months(2022, 2026)[:-2]
    trace = json.loads(Path("cn8-trace.json").read_text())
    expected = Counter((r["month"], r["reporter"], r["partner"], r["status"]) for r in trace["cases"])
    sources, records, counts = [], [], Counter()
    with httpx.Client(timeout=100) as client:
        get = partial(fetch, client)
        raw = get(ECB, dict(startPeriod=dates[0], endPeriod=dates[-1], format="csvdata"))
        fx_hash = hashlib.sha256(raw).hexdigest()
        rates = {r["TIME_PERIOD"]: Decimal(r["OBS_VALUE"]) for r in csv.DictReader(
            io.StringIO(raw.decode("utf-8-sig")))}
        for month in dates:
            params = dict(product=[PARENT, RESIDUAL, *SUBCODES], reporter=REPORTERS,
                          flow="1", freq="M", time=month, indicators="VALUE_IN_EUROS", lang="en")
            raw = get(adapter.base_url, params)
            body = json.loads(raw)
            labels = body["dimension"]["product"]["category"]["label"]
            native = adapter.parse(raw)
            flags = Counter(str(r["status_flag"]) for r in native if r["product"] == RESIDUAL)
            observed = list(parse_panel(native, {month: float(rates[month])}))
            if not observed or any(r["month"] != month for r in observed):
                raise ValueError("Incomplete or wrong month")
            stats, detail = reconcile(observed)
            counts.update(stats)
            records.extend(detail)
            sources.append(dict(month=month, sha256=hashlib.sha256(raw).hexdigest(),
                                label=labels.get(RESIDUAL), updated=body.get("updated"), flags=flags))
            if month == dates[0]:
                print("Eurostat extension", labels.get(RESIDUAL), dict(stats), flush=True)
    actual = Counter((r["month"], r["reporter"], r["partner"], r["case"]) for r in records
                     if r["case"] != "xx_zero_with_numeric")
    amount = sum(Decimal(str(r["euros"])) * rates[r["month"]] for r in records)
    passed = (actual == expected and len(actual) == 821 and sum(counts.values()) == trace["parents"]
              and not set(counts) - {"exact_numeric", "shortfall", "missing_detail", "xx_zero_with_numeric"}
              and all(s["label"] for s in sources)
              and round(amount, 2) == Decimal(str(trace["checks"]["shortfall"])))
    result = dict(status="verified_unallocated" if passed else "review", counts=counts,
                  missing=sum((expected-actual).values()), additional=sum((actual-expected).values()),
                  usd=str(round(amount, 2)), sources=sources, ecb_sha256=fx_hash,
                  retrieved=datetime.now(UTC).isoformat(), history=trace["history"], cn8=trace["cn8"])
    Path("xx-review.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print("Residual review", dict(counts), result["usd"])
    if not passed:
        raise ValueError("Residuals did not reconcile")
    pq.write_table(pa.Table.from_pylist(records), "xx.parquet", compression="zstd")


if __name__ == "__main__":
    main()
