"""Recheck staged Comtrade data independently, with matched mirror and issuer coverage."""

import argparse
import json
import re
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from memory_intel.orchestration.disclosures import load_disclosures
from memory_intel.orchestration.history_panel import HistoryPanel
from memory_intel.orchestration.local_preview import subscription_panel
from memory_intel.orchestration.national import active_national


def audit(root, vintage):
    panel, _ = subscription_panel(root, vintage)
    folder = panel.parent
    metadata = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    with duckdb.connect(config={"memory_limit": "512MB", "threads": 2}) as con:
        gaps = con.execute(
            """
            WITH totals AS (
                SELECT month, reporter, hs6, flow, sum(usd) AS value_usd
                FROM read_parquet(?, union_by_name=true) GROUP BY ALL
            )
            SELECT count(*) FROM totals FULL JOIN read_parquet(?) USING (month, reporter, hs6, flow)
            WHERE world IS NULL OR value_usd IS NULL OR abs(world-value_usd) > 0.01*world
        """,
            [[str(panel), str(folder / "flagged.parquet")], str(folder / "world.parquet")],
        ).fetchone()[0]
        if gaps:
            raise ValueError(f"{gaps} World reconciliation failures")
        if con.execute(
            "SELECT count(*) FROM read_parquet(?) WHERE kg_estimated AND kg IS NOT NULL", [str(panel)]
        ).fetchone()[0]:
            raise ValueError("Estimated kg leaked")
    files = [str(panel)]
    for name in ("history", "context"):
        pointer = root / name / "active.txt"
        if not pointer.is_file():
            continue
        version = pointer.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", version):
            raise ValueError("Invalid active vintage")
        if name == "history":
            files.extend(str(p) for p in (pointer.parent / version).glob("panel_*.parquet"))
    national = active_national(root)
    if national:
        files.extend(str(p) for p in national.glob("panel_*.parquet"))
    with HistoryPanel().cursor(files, "declarations") as con:
        coverage = con.execute("""
            SELECT a.r, count(*), count(distinct a.month), round(avg(a.kg_estimated::INT)*100,2),
                   round(avg((b.r IS NULL)::INT)*100,2),
                   round(avg((b.r IS NOT NULL AND b.revision=a.revision)::INT)*100,2)
            FROM keyed a LEFT JOIN keyed b ON a.month=b.month AND a.hs6=b.hs6
            AND a.flow<>b.flow AND a.r=b.p AND a.p=b.r GROUP BY a.r ORDER BY a.r
        """).fetchall()
    records = list(load_disclosures(root).get("records", []))
    if pointer.is_file():
        records += json.loads((pointer.parent / (version + ".json")).read_text(encoding="utf8"))[
            "financials"
        ]
    names = [r["company"].lower() for r in records if r.get("value") is not None]
    missing = [
        name
        for name in ("Kioxia", "Samsung", "SK hynix", "Micron", "Western Digital", "Sandisk")
        if not any(name.lower() in n and "/" not in n for n in names)
    ]
    return dict(
        vintage=vintage,
        world_failures=gaps,
        missing_companies=missing,
        comtrade=metadata["coverage"],
        reporters={
            r: dict(rows=n, months=m, kg_estimated_pct=k, unmatched_pct=u, matched_same_revision_pct=v)
            for r, n, m, k, u, v in coverage
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vintage", required=True)
    args = parser.parse_args()
    root = ROOT / "data"
    report = audit(root, args.vintage)
    (root / "audit").mkdir(exist_ok=True)
    with (root / "audit/improvement_log.jsonl").open("a", encoding="utf8") as f:
        f.write(json.dumps(report) + "\n")
    print(json.dumps(report, indent=2))
    if report["missing_companies"] or any(not r["rows"] for r in report["comtrade"].values()):
        raise SystemExit(1)
