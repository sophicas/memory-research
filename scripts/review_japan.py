"""Compare archived Japanese panels to e-Stat commodity files without promotion."""
from collections import Counter, defaultdict
from functools import partial
import os
import tempfile
import hashlib
import json
from pathlib import Path
import sys
import time

import httpx
import pyarrow.parquet as pq

from scripts.action_data import PRODUCTS, PROXIES, bootstrap
from scripts.watch_publications import fetch
from memory_intel.orchestration.jp_trade import japan_month
from memory_intel.orchestration.national import resolve_partner
from scripts.review_world import compare
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.jp_world import FILES, parse_values


def explain(rows, key, archived, world):
    """Diagnose differences in yen without treating excluded declarations as bilateral."""
    mapped = excluded = 0
    labels = Counter()
    for row in rows:
        if (row["month"], row["flow"], row["native_code"][:6]) != key:
            continue
        partner = resolve_partner(row)
        if partner and partner != "JP":
            mapped += row["amount"]
        else:
            excluded += row["amount"]
            labels[row["partner_native"], row["partner_name"]] += 1
    return dict(mapped_matches_archive=mapped == archived,
                all_rows_match_world=mapped + excluded == world,
                excluded=[dict(code=k[0], label=k[1], rows=n) for k, n in sorted(labels.items())])


def diagnose(client, registry, failures):
    if not failures or not os.getenv("JAPAN_ESTAT_APP_ID"):
        return
    adapter = registry.create_adapter("trade_jp_estat")
    try:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            months = sorted({key[0] for key in failures})
            bootstrap(root, months, True)
            for month in months:
                rows = list(japan_month(root, adapter, partial(fetch, client), month, PRODUCTS + PROXIES))
                for key, (comparison, archived, world) in failures.items():
                    if key[0] == month:
                        info = explain(rows, key, archived, world)
                        if os.environ["JAPAN_ESTAT_APP_ID"] in json.dumps(info, ensure_ascii=False):
                            raise ValueError("Unsafe diagnostics")
                        comparison["diagnosis"] = info
    except Exception as exc:
        # Never log a request URL or let an optional diagnostic mask a failed comparison.
        print("Partner diagnostics unavailable", type(exc).__name__)


def review(folder, year, client, registry):
    failures = {}
    export, imports, last = FILES[year]
    report = {"year": year, "files": [], "comparisons": []}
    observed = defaultdict(int)
    for i in range(1, last + 1):
        month = f"{year}-{i:02}"
        rows = pq.read_table(folder / f"panel_JP_{month}.parquet",
                             columns=["reporter", "source_id", "month", "flow", "hs6",
                                      "valuation", "native_currency", "native_value"])
        for row in rows.to_pylist():
            direction = row["flow"]
            if (row["month"] != month or row["native_currency"] != "JPY" or row["reporter"] != "JP"
                    or row["source_id"] != "trade_jp_estat"
                    or row["valuation"] != {"import": "CIF", "export": "FOB"}[direction]
                    or row["native_value"] < 0 or int(row["native_value"]) != row["native_value"]):
                raise ValueError("Incompatible national panel")
            observed[month, direction, row["hs6"]] += int(row["native_value"])
    for flow, file_id in [("export", export), ("import", imports)]:
        time.sleep(1)
        response = client.get("https://www.e-stat.go.jp/en/stat-search/file-download",
                              params={"fileKind": "1", "statInfId": file_id})
        response.raise_for_status()
        raw = response.content
        print(year, flow, file_id, response.status_code, len(raw), flush=True)
        products = PRODUCTS + PROXIES
        try:
            values = parse_values(raw, year, flow, products, last)
        except ValueError:
            # Report schema only, never trade values.
            header = raw.splitlines()[0][:300].decode("ascii", errors="replace") if raw else ""
            if "Year" in header and "HS" in header:
                print("Header", repr(header), flush=True)
            raise
        report["files"].append(dict(flow=flow, id=file_id, sha256=hashlib.sha256(raw).hexdigest()))
        for i in range(1, last + 1):
            month = f"{year}-{i:02}"
            for hs in products:
                key = month, flow, hs
                status, pct = compare(observed.get(key), values.get(key))
                report["comparisons"].append(dict(month=month, flow=flow, product=hs,
                    status=status, difference_pct=pct, exact=key in values and observed.get(key) == values[key]))
                if status == "outside_tolerance":
                    failures[key] = report["comparisons"][-1], observed[key], values[key]
    diagnose(client, registry, failures)
    return report


def main():
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if registry.get_source_config("trade_jp_estat").is_blocked:
        raise PermissionError("Source disabled")
    folder, = Path("national").glob("v*")
    failed = False
    with httpx.Client(timeout=90) as client:
        for year in sorted(FILES, reverse=True) if sys.argv[1] == "all" else [int(sys.argv[1])]:
            report = review(folder, year, client, registry)
            Path(f"comparison-{year}.json").write_text(json.dumps(report, indent=2))
            counts = Counter(r["status"] for r in report["comparisons"])
            print(year, dict(counts), "exact", sum(r["exact"] for r in report["comparisons"]))
            failed |= bool(set(counts) - {"within_tolerance", "both_zero"})
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
