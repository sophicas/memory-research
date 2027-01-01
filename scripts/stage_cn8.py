"""Extend an isolated public bundle only. Never edit the supplied live data directory."""
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import shutil
import sys

import duckdb

from scripts.compare_cn8_live import VINTAGE, controls
from memory_intel.orchestration.history import SUBCODES, query_cn8_report

BASE = "v20261231_012929_cn"


def months(first, last):
    return [f"{year}-{m:02d}" for year in range(first, last+1) for m in range(1, 13)]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def validate_month(db, path, month):
    allowed = set(SUBCODES)
    if month < "2017-01":
        allowed.difference_update({"85423211", "85423219"})
        allowed.add("85423210")
    result = db.execute("""
        SELECT count(*), count(DISTINCT (reporter, partner, flow, cn8)),
               list(DISTINCT cn8), count(*) FILTER (WHERE month IS DISTINCT FROM ?
               OR euros IS NULL OR NOT isfinite(euros) OR euros < 0
               OR partner IS NULL OR partner='AN' OR reporter IS NULL OR flow IS NULL
               OR flow NOT IN ('import','export') OR usd IS NULL OR NOT isfinite(usd) OR usd < 0)
        FROM read_parquet(?)
    """, [month, str(path)]).fetchone()
    n, unique, codes, invalid = result
    if not n or n != unique or invalid or not set(codes) <= allowed:
        raise ValueError(f"Invalid CN detail for {month}")
    return n


def check_parents(db, children, parents, *, first="2010-01", last="2021-12"):
    # Independent of route selection. No cross-corridor netting or treating absent zeros as matches.
    mismatches = db.execute("""
        WITH detail AS (
            SELECT month, reporter, partner, flow, sum(euros) AS eur, sum(usd) AS converted
            FROM read_parquet(?, union_by_name=true) GROUP BY ALL
        ), controls AS (
            SELECT month, reporter, partner, flow, euros, usd
            FROM read_parquet(?, union_by_name=true)
            WHERE hs6='854232' AND month BETWEEN ? AND ? AND partner <> 'AN'
        )
        SELECT count(*), count(DISTINCT (month, reporter, partner, flow)),
               count(*) FILTER (WHERE eur IS NULL OR euros IS NULL OR eur <> euros
                  OR NOT isfinite(eur) OR NOT isfinite(euros) OR NOT isfinite(usd)
                  OR usd IS NULL OR converted IS NULL OR NOT isfinite(converted) OR abs(usd-converted) > 0.005)
        FROM controls FULL JOIN detail USING (month, reporter, partner, flow)
    """, [list(map(str, children)), list(map(str, parents)), first, last]).fetchone()
    n, unique, errors = mismatches
    if n != unique or errors or not n:
        raise ValueError(f"Historical CN parent mismatch: {errors} differences, {n-unique} duplicates")
    return n


def stage(data, early, later, *, rehearsal_base=None):
    pointer = data / "cn8" / "active.txt"
    retained = rehearsal_base or BASE
    base = pointer.parent / retained
    history = data / "history"
    if pointer.read_text().strip() != retained or (not rehearsal_base and (
            (history / "active.txt").read_text().strip() != VINTAGE
            or not (data.parent / ".gcloudignore").is_file())):
        raise ValueError("Expected disposable Cloud Run bundle with pinned vintages")
    original = json.loads((base / "manifest.json").read_text())
    modern = months(2022, 2026)[:-2]
    names = {f"panel_{m}.parquet" for m in modern}
    if {p.name for p in base.glob("panel_*.parquet")} != names:
        raise ValueError("Expected all 58 retained months")
    vintage = datetime.now(UTC).strftime("v%Y%m%d_%H%M%S_cn")
    dest = pointer.parent / vintage
    dest.mkdir()
    meta = dict(vintage=vintage, retained=retained, rehearsal=bool(rehearsal_base), start="2010-01", end="2026-10",
                data_label="REAL_PARTIAL", is_synthetic=False, rows=0, files={}, archives=[],
                products=sorted([*SUBCODES, "85423210"]), excluded_historical_partner="AN")
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        def add(source, month):
            target = dest / f"panel_{month}.parquet"
            if target.exists():
                raise ValueError("Overlapping CN months")
            shutil.copyfile(source, target)
            meta["rows"] += validate_month(db, target, month)
            meta["files"][target.name] = digest(target)

        for root, dates in [(early, months(2010, 2016)), (later, months(2017, 2021))]:
            controls(root, dates)
            manifest = json.loads((root / "manifest.json").read_text())
            meta["archives"].append(dict(sha256=digest(root / "manifest.json"),
                                         sources=manifest["sources"], ecb_sha256=manifest["ecb_sha256"]))
            for month in dates:
                path = root / f"detail_{month}.parquet"
                if path.name not in manifest["files"]:
                    raise ValueError("Unverified historical detail")
                add(path, month)
        parents = ([p for root in (early, later) for p in root.glob("control_*.parquet")]
                   if rehearsal_base else sorted((history / VINTAGE).glob("panel_*.parquet")))
        total = check_parents(db, sorted(dest.glob("panel_*.parquet")), parents)
        if total != 216435 or meta["rows"] != 733292:
            raise ValueError("Historical counts differ from reviewed release")
        for month in modern:
            source = base / f"panel_{month}.parquet"
            add(source, month)
            if meta["files"][source.name] != original["files"][source.name]:
                raise ValueError("Retained CN digest mismatch")
    (dest / "manifest.json").write_text(json.dumps(meta), encoding="utf8")
    report, _ = query_cn8_report(data, vintage=vintage)
    if not report or report[0]["start"] != meta["start"] or report[0]["end"] != meta["end"]:
        raise ValueError("Combined CN query failed")
    temp = pointer.with_suffix(".new")
    temp.write_text(vintage, encoding="ascii")
    temp.replace(pointer)
    print("Combined CN8", vintage, len(meta["files"]), meta["rows"])


if __name__ == "__main__":
    stage(*(Path(a) for a in sys.argv[1:]))
