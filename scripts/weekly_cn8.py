"""Verify an isolated modern CN8 reconstruction against HS6, XX and public mix controls."""

import argparse
import hashlib
from collections import defaultdict
from decimal import Decimal
import json
from pathlib import Path

import duckdb
import pyarrow.parquet as pq

from memory_intel.orchestration.history import build_history, CN8_LABELS, COMEXT
from scripts.stage_cn8 import check_parents, digest, validate_month
from scripts.stage_japan import EU
from scripts.stage_xx import BASE, DATES, VINTAGE, index_rows

PRODUCTION = "v20270101_112546_cn"
# Canonical rows from recovered revision 00045, 58 modern shards including XX.
PRODUCTION_DIGEST = "43e43ec878fa96b705c6512d2349e93f7678d2b0cd7f81bf68a44747591cfa7e"
# 986 month/flow/label totals verified against the archived 00045 mix response.
MIX_DIGEST = "1644e79245e1c15487cba0c9848707372514d2695744bb274d93516490027371"


def declaration_digest(db, paths):
    rows = db.execute("""
        SELECT month, reporter, partner, flow, cn8, revision, source_id, valuation,
               euros, usd, kg, supplementary, qty, qty_unit, kg_estimated, re_export_flag
        FROM read_parquet(?, union_by_name=true)
        ORDER BY month, reporter, partner, flow, cn8
    """, [list(map(str, paths))])
    result = hashlib.sha256()
    while batch := rows.fetchmany(4096):
        for row in batch:
            result.update(json.dumps(row, allow_nan=False, separators=(",", ":")).encode() + b"\n")
    return result.hexdigest()


def production_mix(db, paths):
    totals = defaultdict(Decimal)
    for month, flow, code, usd in db.execute("""
        SELECT month, flow, cn8, sum(cast(usd AS DECIMAL(30,12)))
        FROM read_parquet(?, union_by_name=true) GROUP BY ALL
    """, [list(map(str, paths))]).fetchall():
        totals[month, flow, CN8_LABELS[code]] += usd
    return totals


def mix_digest(values):
    rows = [(*key, str(value)) for key, value in sorted(values.items())]
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def verify_mix(db, paths, reference=None):
    actual = production_mix(db, paths)
    if reference is None:
        if len(actual) != 986 or mix_digest(actual) != MIX_DIGEST:
            raise ValueError("Monthly CN8 mix differs from recovered production 00045")
        return len(actual)
    if reference["cn8_vintage"] != PRODUCTION:
        raise ValueError("Review changed production CN8 vintage")
    expected = defaultdict(Decimal)
    for r in reference["rows"]:
        if r["source"] == COMEXT and r["month"] in DATES:
            expected[r["month"], r["flow"], r["label"]] += Decimal(str(r["usd"]))
    if not expected or expected.keys() != actual.keys() or any(
        not value.is_finite() or not actual[k].is_finite() or abs(value - actual[k]) > Decimal("0.005")
        for k, value in expected.items()
    ):
        raise ValueError("Monthly CN8 mix differs from production")
    return len(actual)


def verify(db, folder, history, xx):
    manifest = json.loads((folder / "manifest.json").read_text())
    files = [folder / f"panel_{m}.parquet" for m in DATES]
    if set(folder.glob("panel_*.parquet")) != set(files) or set(manifest["files"]) != {p.name for p in files}:
        raise ValueError("Unexpected reconstruction inventory")
    n = 0
    for month, path in zip(DATES, files, strict=True):
        if digest(path) != manifest["files"][path.name]:
            raise ValueError(f"Changed CN8 file for {month}")
        n += validate_month(db, path, month)
    review = json.loads((xx / "xx-review.json").read_text())
    residual = xx / "xx.parquet"
    extra = pq.read_table(residual).to_pylist()
    if (review["status"] != "verified_unallocated" or review["cn8"] != BASE
            or review["history"] != VINTAGE or len(extra) != 824 or set(index_rows(extra)) != set(DATES)
            or round(sum(Decimal(str(r["usd"])) for r in extra), 2) != Decimal("585024.87")):
        raise ValueError("Unexpected XX controls")
    if n != manifest["rows"] or n + len(extra) != 1047321 - 733292:
        raise ValueError("Unexpected 2022–2026 CN8 row count")
    detail = [*files, residual]
    parents = check_parents(db, detail, sorted(history.glob("panel_*.parquet")), first=DATES[0], last=DATES[-1])
    cells = verify_mix(db, detail)
    fingerprint = declaration_digest(db, detail)
    if fingerprint != PRODUCTION_DIGEST:
        raise ValueError("CN8 declarations differ from recovered production 00045")
    return dict(first=DATES[0], last=DATES[-1], months=len(DATES), numeric=n, unallocated=len(extra),
                parents=parents, mix_controls=cells, production=PRODUCTION, reconstruction=manifest["vintage"],
                 declarations_sha256=fingerprint, manifest_sha256=digest(folder / "manifest.json"),
                 xx_sha256=digest(residual))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reconstruct", action="store_true")
    args = parser.parse_args()
    work = Path("archives/modern")
    if args.reconstruct:
        if work.exists():
            raise ValueError("Cannot replace a restored reconstruction")
        scratch = Path("cn8-scratch")
        vintage = build_history(scratch, detail=True, include_xx=False, end=DATES[-1], allow_live=True)
        (scratch / "cn8" / vintage).rename(work)
    history = Path("data/history")
    if (history / "active.txt").read_text().strip() != EU:
        raise ValueError("Unexpected HS6 baseline")
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        result = verify(db, work, history / EU, Path("archives/xx"))
    result["weekly_hs6"] = EU
    (Path("data/audit") / "modern_cn8.json").write_text(json.dumps(result, indent=2))
    print(f"Reconstructed CN8 {result['first']} through {result['last']}: "
          f"{result['numeric']:,} numeric and {result['unallocated']} XX rows reconciled against "
          f"{result['parents']:,} bilateral HS6 declarations and {result['mix_controls']:,} "
          f"monthly production totals ({PRODUCTION}). All declaration fields matched recovered 00045.")


if __name__ == "__main__":
    main()
