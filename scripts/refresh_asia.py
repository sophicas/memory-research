#!/usr/bin/env python
"""Build a bounded local Comtrade Asia panel.

Examples
--------
``python scripts/refresh_asia.py --start 2017-01 --end 2026-10 --products 854232``
``python scripts/refresh_asia.py --vintage v20261228_230000 --max-calls 2 --sleep 0``

The command never changes ``data/asia/active.txt``.  Promotion is a separate,
reviewable step after checks of completeness, truncation, and source terms.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from memory_intel.orchestration.asia import ASIA_REPORTERS, GLOBAL_REPORTERS, build_asia  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch official keyless UN Comtrade monthly preview data")
    parser.add_argument("--root", type=Path, default=Path("data"), help="data directory")
    parser.add_argument("--start", default="2017-01")
    parser.add_argument("--end", default="2026-10")
    parser.add_argument("--reporters", nargs="+", choices=sorted(GLOBAL_REPORTERS), default=list(ASIA_REPORTERS))
    parser.add_argument("--products", nargs="+", default=["854232"], help="HS6 code(s)")
    parser.add_argument("--vintage", help="reuse this vYYYYMMDD_HHMMSS cache for resumability")
    parser.add_argument("--sleep", type=float, default=1.2, help="seconds between successful requests")
    parser.add_argument("--max-calls", type=int, help="bounded preview calls, useful for smoke tests")
    args = parser.parse_args()
    manifest = build_asia(args.root, start=args.start, end=args.end, reporters=args.reporters, products=args.products, vintage=args.vintage, sleep_s=max(0.0, args.sleep), max_calls=args.max_calls)
    print(f"vintage={manifest['vintage']} rows={manifest['rows']} requests={manifest['requests']} skipped={manifest['skipped_unavailable']} truncated={len(manifest['truncated_responses'])}")
    print(f"parquet={args.root / 'asia' / manifest['vintage'] / 'trade.parquet'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
