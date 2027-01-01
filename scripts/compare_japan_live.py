"""Compare all EU declarations exposed to the 2007–2016 Japanese memory extension."""
import hashlib
import json
from pathlib import Path
import sys

import duckdb
import httpx

from scripts.compare_cn8_live import compare, COMEXT
from scripts.watch_publications import fetch


def controls(data):
    root = data / "history"
    version = (root / "active.txt").read_text().strip()
    files = sorted(map(str, (root / version).glob("panel_*.parquet")))
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        rows = db.execute("""
            SELECT month, reporter, partner, flow, revision, euros, usd, kg
            FROM read_parquet(?, union_by_name=true)
            WHERE partner='JP' AND hs6='854232' AND month<'2017-01'
            ORDER BY ALL
        """, [files]).fetchall()
    expected = {r[:4]: dict(revision=r[4], euros=r[5], usd=r[6], kg=r[7]) for r in rows}
    if not expected or len(expected) != len(rows):
        raise ValueError("Incomplete or duplicate EU-Japan declarations")
    return expected


def fingerprint(expected):
    # Include full precision and nulls when comparing the two Parquet vintages.
    return hashlib.sha256(json.dumps(sorted(expected.items()), sort_keys=True, allow_nan=False).encode()).hexdigest()


def review(expected, get):
    months = [f"{year}-{m:02}" for year in range(2007, 2017) for m in range(1, 13)]
    def japan_only(url, params):
        return get(url, dict(params, partner="JP"))
    result = compare(expected, months, japan_only)
    print("EU-Japan controls", {k: v for k, v in result.items() if k != "differences"},
          "digest", fingerprint(expected), flush=True)
    if result["differences"]:
        print("Differences", result["differences"])
        raise ValueError("EU-Japan declarations differ")
    return result


if __name__ == "__main__":
    with httpx.Client(timeout=90) as client:
        review(controls(Path(sys.argv[1])), lambda url, params: fetch(client, url, params))
