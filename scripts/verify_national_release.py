"""Read-only acceptance checks for the reviewed 52927446283 national overlay."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from memory_intel.orchestration.revisions import check_release
from memory_intel.api.route_metrics import corridor_detail

# Sorted declarations from the independently checked Census, e-Stat and EU cases.
CONTROL_DIGEST = "e9785648a70da66d35ac13ce53f62eb32bbbc39ae241580eeda5a99e13e35240"


def validate_revisions(report):
    for kind, expected in (("panel", 75390), ("detail", 138259)):
        counts = report[kind]
        if counts.get("unchanged") != expected or set(counts) != {"unchanged", "added"}:
            raise ValueError(f"Unexpected revisions in {kind}")
    if sum(report["panel"].values()) != 312848:
        raise ValueError("Unexpected national panel size")


def conflict_digest(db):
    pairs = db.execute("""
        SELECT DISTINCT r,p FROM keyed WHERE r IN ('US','JP') AND flow='export'
        AND month < '2022-01' AND hs6='854232' AND usd=0
        AND p IN (SELECT DISTINCT r FROM keyed WHERE source_id='trade_eurostat_comext')
    """).fetchall()
    lines = []
    for src, dst in pairs:
        rows = corridor_detail(db, "hs6='854232' AND month < '2022-01'", [], [src], [dst], src, dst)
        for r in rows:
            if r["origin"] != src or r["zero_side"] != "export":
                continue
            ex, im = r["exporter_evidence"], r["importer_evidence"]
            if r["value_usd"] != 0:
                raise ValueError("Zero displaced by a mirror")
            lines.append("|".join([src, dst, r["month"], ex["revision"], ex["source_id"],
                                   im["source_id"], ex["valuation"], im["valuation"],
                                   format(r["importer_usd"], ".2f")]))
    return len(lines), hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()


def verify(previous, staged):
    with tempfile.TemporaryDirectory() as tmp:
        report = check_release(previous, staged, Path(tmp) / "changes")
        validate_revisions(report)
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        path = staged / "history/prepared/resolved.parquet"
        db.read_parquet(str(path)).create_view("keyed")
        if db.execute("""SELECT count(*) FROM keyed WHERE source_id IS NULL OR source_id NOT IN
                      ('trade_eurostat_comext','trade_jp_estat','trade_us_census')""").fetchone()[0]:
            raise ValueError("Unexpected public source")
        count, digest = conflict_digest(db)
        if count != 650 or digest != CONTROL_DIGEST:
            raise ValueError(f"Disputed corridor controls changed ({count} rows, {digest})")
        report["verified_conflicts"] = count
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    verify(Path(sys.argv[1]), Path(sys.argv[2]))
