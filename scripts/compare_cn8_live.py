"""Compare historical Comext controls to public declarations without publishing data."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

import httpx
import pyarrow.parquet as pq

from scripts.watch_publications import COMEXT, fetch

URL = "https://memory-intel-dashboard-1072959718789.asia-southeast1.run.app/api/trade/history"
VINTAGE = "v20261231_013205"


def controls(root, months):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf8"))
    if (manifest["status"] != "research_only" or [p["month"] for p in manifest["periods"]] != months
            or set(manifest["totals"]) != {"exact"}):
        raise ValueError("Invalid candidate coverage or reconciliation")
    expected = {}
    files = {**manifest["files"], **{g["path"]: g["sha256"] for g in manifest["historical_groups"]}}
    for name, digest in files.items():
        path = root / name
        if path.resolve().parent not in (root.resolve(), (root / "historical_groups").resolve()):
            raise ValueError("Unexpected candidate path")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Candidate digest mismatch")
        if name.startswith("detail_"):
            continue
        for row in pq.read_table(path).to_pylist():
            if row["hs6"] != "854232":
                if row["partner"] == "AN" and len(row["hs6"]) == 8:
                    continue
                raise ValueError("Invalid control product")
            key = row["month"], row["reporter"], row["partner"], row["flow"]
            if key in expected or key[0] not in months or row["source_id"] != COMEXT:
                raise ValueError("Unexpected control key")
            expected[key] = row
    if len(expected) != manifest["totals"]["exact"]:
        raise ValueError("Incomplete candidate controls")
    return expected


def compare(expected, months, get):
    seen, counts, issues = set(), Counter(), defaultdict(Counter)
    page, total = 1, None
    while True:
        params = dict(counting="declarations", source_id=COMEXT, hs_code="854232",
                      date_from=months[0], date_to=months[-1], page_size=500, page=page)
        data = json.loads(get(URL, params))
        if total is None:
            total = data["total_count"]
        if (data["snapshot_meta"]["snapshot_id"] != "history:" + VINTAGE
                or data["counting"] != "declarations" or data["total_count"] != total
                or data["page"] != page or data["page_size"] != 500
                or len(data["rows"]) != min(500, total - len(seen))):
            raise ValueError("Unstable or incomplete production response")
        for r in data["rows"]:
            key = r["period_key"], r["reporter_code_native"], r["partner_code_native"], r["flow_code"]
            if (key in seen or key[0] not in months or r["vintage_id"] != VINTAGE or r["is_synthetic"]
                    or r["source_id"] != COMEXT or r["native_currency"] != "EUR"
                    or r["product_code_native"] != "854232"):
                raise ValueError("Duplicate or unexpected live declaration")
            seen.add(key)
            old = expected.get(key)
            if old is None:
                issues[key[0]]["live_only"] += 1
                continue
            differences = []
            if old["revision"] != r["classification_revision"]:
                differences.append("revision")
            if old["euros"] != r["native_value"]:
                differences.append("eur")
            if round(old["usd"], 2) != r["canonical_usd_value"]:
                differences.append("usd")
            if (None if old["kg"] is None else round(old["kg"], 2)) != r["quantity_1"]:
                differences.append("kg")
            if differences:
                issues[key[0]]["+".join(differences)] += 1
            else:
                counts["exact_historical" if key[2] == "AN" else "exact"] += 1
        if len(seen) == total:
            break
        page += 1
    for key in expected.keys() - seen:
        issues[key[0]]["candidate_only"] += 1
    return dict(vintage=VINTAGE, first=months[0], last=months[-1], pages=page,
                candidate=len(expected), live=total, matched=dict(counts), differences=dict(issues))


if __name__ == "__main__":
    first, last = map(int, sys.argv[1:])
    if (first, last) not in {(2010, 2016), (2017, 2021)}:
        raise ValueError("Unexpected comparison window")
    months = [f"{y}-{m:02d}" for y in range(first, last+1) for m in range(1, 13)]
    expected = controls(Path("cn-private"), months)
    with httpx.Client(timeout=90) as client:
        result = compare(expected, months, lambda url, params: fetch(client, url, params))
    Path("comparison.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print("CN8 comparison", {k: v for k, v in result.items() if k != "differences"})
    if result["differences"]:
        raise SystemExit("Review required before staging")
