"""Replay sealed T010001 evidence offline. Emit counts only, never activate data."""
from collections import Counter, defaultdict
from decimal import Decimal
import json
from pathlib import Path
import sys

import pyarrow.parquet as pq

from scripts.sg_candidate import FLOWS, split, window
from memory_intel.orchestration.singstat_audit import component_checks


def inspect_month(rows):
    """Compare each World flow with all non-overlapping HS6 markets, including residuals."""
    controls, markets = {}, defaultdict(list)
    exports = defaultdict(dict)
    counts = Counter()
    for row in rows:
        if row["product"] != "854232" or row["role"] == "region":
            continue
        flow = row["kind"]
        value = None if row["native_sgd"] is None else Decimal(str(row["native_sgd"]))
        if row["role"] == "world":
            if flow in controls:
                raise ValueError("Repeated World control")
            controls[flow] = value
        elif row["role"] in {"partner", "residual", "unassigned"}:
            markets[flow].append(value)
        else:
            raise ValueError("Unexpected market role")
        if flow != "MERCHANDISE IMPORTS":
            exports[row["market"]][flow] = value
    for flow in FLOWS:
        total, parts = controls.get(flow), markets[flow]
        if total is None or not parts or None in parts:
            counts["world_incomplete"] += 1
        elif abs(total - sum(parts)) > total / 100:
            counts["world_outside"] += 1
        else:
            counts["world_pass"] += 1
    for group in exports.values():
        total = group.get("MERCHANDISE EXPORTS")
        parts = [group.get(k) for k in ("DOMESTIC EXPORTS", "RE-EXPORTS")]
        if total is None or all(v is None for v in parts):
            counts["incomplete"] += 1
            continue
        available = [v for v in parts if v is not None]
        gap = total - sum(available)
        if not gap:
            counts["single_equal" if None in parts else "exact"] += 1
            continue
        if None in parts:
            status = "missing_domestic" if parts[0] is None else "missing_reexport"
        elif abs(gap) == 1000 and all(v % 1000 == 0 for v in [total, *parts]):
            status = "rounding_compatible_unconfirmed"
        else:
            status = "other_gap"
        direction = "positive" if gap > 0 else "negative"
        threshold = "over_1pct" if abs(gap) > total / 100 else "within_1pct"
        counts[f"{status}_{direction}_{threshold}"] += 1
    return counts


def replay(root, start, end, queue=None):
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf8"))
    periods = manifest["periods"]
    version = manifest.get("audit_version", 1)
    if version not in (1, 2):
        raise ValueError("Unknown audit version")
    if (manifest["status"] != "research_only" or manifest["metadata"]["classification"] != "AHTN2022"
            or [p["month"] for p in periods] != window(start, end, "854232")):
        raise ValueError("Candidate window or provenance mismatch")
    counts, totals = Counter(), Counter()
    for period in periods:
        month = period["month"]
        stored = {kind: pq.read_table(root / f"{kind}_SG_{month}.parquet").to_pylist()
                  for kind in ("evidence", "panel", "reexports")}
        evidence = stored["evidence"]
        rows = [dict(partner_name_native=r["market"], trade_type_native=r["kind"],
                     product_code_native=r["product"], period_native=month,
                     currency="SGD", table_id="T010001",
                     value=None if r["native_sgd"] is None else r["native_sgd"] / 1000)
                for r in evidence]
        rebuilt, review = split(rows, month, period["usd_per_sgd"])
        archived = component_checks(rows, legacy=True) if version == 1 else review["checks"]
        if rebuilt != stored or archived != period["checks"]:
            raise ValueError(f"Replay mismatch in {month}")
        totals.update({kind: len(records) for kind, records in stored.items()})
        counts.update(inspect_month(evidence))
        if review["review"]:
            counts["review_months"] += 1
        if queue is not None:
            for gap in review["discrepancies"]:
                if "missing" in gap:
                    queue.append(dict(month=month, market=gap["market"], missing=gap["missing"],
                                      exceeds_one_percent=gap["exceeds_one_percent"],
                                      source_hashes=period["response_sha256"]))
    if totals != manifest["totals"]:
        raise ValueError("Candidate totals mismatch")
    return dict(months=len(periods), **counts)


if __name__ == "__main__":
    queue = []
    report = replay(Path(sys.argv[1]), *sys.argv[2:], queue=queue)
    Path("sg-investigations.json").write_text(json.dumps(queue, indent=2), encoding="utf8")
    print("SG reconciliation", json.dumps(report, sort_keys=True))
