"""Extend an isolated bundle with verified 854232XX cells. No changes to HS6 files."""
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal
import json
from pathlib import Path
import shutil
import sys

import pyarrow as pa
import pyarrow.parquet as pq

from scripts.stage_cn8 import digest, months, VINTAGE
from memory_intel.orchestration.history import CN8_RESIDUAL, COMEXT

BASE = "v20270101_084147_cn"
DATES = months(2022, 2026)[:-2]


def index_rows(rows):
    result = defaultdict(list)
    seen = set()
    for row in rows:
        key = row["month"], row["reporter"], row["partner"]
        if (key in seen or row["month"] not in DATES or row["source_id"] != COMEXT
                or row["cn8"] != CN8_RESIDUAL or row["flow"] != "import"
                or row["revision"] != "HS2022" or row["euros"] < 0 or row["usd"] < 0):
            raise ValueError("Invalid or duplicate XX record")
        seen.add(key)
        result[row["month"]].append(row)
    return result


def reconcile(rows, parents):
    sums = defaultdict(Decimal)
    for row in rows:
        if row["flow"] == "import":
            key = row["month"], row["reporter"], row["partner"]
            sums[key] += Decimal(str(row["euros"]))
    if dict(sums) != parents:
        raise ValueError("Combined CN8 differs from HS6 including zero and missing declarations")


def live_parents(data):
    folder = data / "history"
    if (folder / "active.txt").read_text().strip() != VINTAGE:
        raise ValueError("Unexpected history")
    parents = {}
    for path in sorted((folder / VINTAGE).glob("panel_*.parquet")):
        for r in pq.read_table(path, columns=["month", "reporter", "partner", "euros"],
                               filters=[("hs6", "=", "854232"), ("flow", "=", "import"),
                                        ("month", ">=", DATES[0]), ("month", "<=", DATES[-1])]).to_pylist():
            key = r["month"], r["reporter"], r["partner"]
            if key in parents:
                raise ValueError("Duplicate HS6 import")
            parents[key] = Decimal(str(r["euros"]))
    return parents


def stage(data, archive, *, rehearsal=None):
    pointer = data / "cn8" / "active.txt"
    version = pointer.read_text().strip()
    if rehearsal is None and (version != BASE or not (data.parent / ".gcloudignore").is_file()):
        raise ValueError("Expected pinned CN8 in a disposable Cloud Run bundle")
    src = pointer.parent / version
    original = json.loads((src / "manifest.json").read_text())
    review = json.loads((archive / "xx-review.json").read_text())
    extra = pq.read_table(archive / "xx.parquet").to_pylist()
    monthly = index_rows(extra)
    if (review["cn8"] != BASE or review["history"] != VINTAGE or review["status"] != "verified_unallocated"
            or len(extra) != 824 or set(monthly) != set(DATES)
            or round(sum(Decimal(str(r["usd"])) for r in extra), 2) != Decimal("585024.87")):
        raise ValueError("Unexpected XX archive")
    parents = live_parents(data) if rehearsal is None else rehearsal
    if len(parents) != 41997:
        raise ValueError("Unexpected HS6 coverage")
    dates = months(2010, 2026)[:-2]
    if set(original["files"]) != {f"panel_{m}.parquet" for m in dates}:
        raise ValueError("Incomplete original manifest")
    vintage = datetime.now(UTC).strftime("v%Y%m%d_%H%M%S_cn")
    dest = pointer.parent / vintage
    dest.mkdir()
    manifest = dict(original, vintage=vintage, retained=version, extension=review, files={}, rows=0,
                    products=sorted(set(original["products"]) | {CN8_RESIDUAL}))
    for month in dates:
        path = src / f"panel_{month}.parquet"
        target = dest / path.name
        if digest(path) != original["files"][path.name]:
            raise ValueError("Retained file changed")
        if month not in monthly:
            shutil.copyfile(path, target)
        else:
            table = pq.read_table(path)
            if CN8_RESIDUAL in table["cn8"].to_pylist():
                raise ValueError("XX already included")
            addition = pa.Table.from_pylist(monthly[month], schema=table.schema)
            combined = pa.concat_tables([table, addition])
            pq.write_table(combined, target, compression="zstd")
            saved = pq.read_table(target)
            if not saved.equals(combined):
                raise ValueError("CN8 round trip mismatch")
            reconcile(saved.to_pylist(), {k:v for k,v in parents.items() if k[0] == month})
        manifest["files"][path.name] = digest(target)
        manifest["rows"] += pq.read_metadata(target).num_rows
    if manifest["rows"] != 1047321:
        raise ValueError("Unexpected combined count")
    (dest / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
    temp = pointer.with_suffix(".new")
    temp.write_text(vintage, encoding="ascii")
    temp.replace(pointer)
    print("Verified CN8 extension", vintage, manifest["rows"], len(parents))


if __name__ == "__main__":
    stage(*(Path(a) for a in sys.argv[1:]))
