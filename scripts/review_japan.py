"""Compare archived Japanese panels to e-Stat commodity files without promotion."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys
import time

import httpx
import pyarrow.parquet as pq

from scripts.action_data import PRODUCTS, PROXIES
from scripts.review_world import compare
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.jp_world import FILES, parse_values


def review(folder, year, client):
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
            report = review(folder, year, client)
            Path(f"comparison-{year}.json").write_text(json.dumps(report, indent=2))
            counts = Counter(r["status"] for r in report["comparisons"])
            print(year, dict(counts), "exact", sum(r["exact"] for r in report["comparisons"]))
            failed |= bool(set(counts) - {"within_tolerance", "both_zero"})
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
