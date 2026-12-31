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

from memory_intel.orchestration.asia import (
    PRODUCTS,
    PROXIES,
    DEFAULT_REPORTERS,
    GLOBAL_REPORTERS,
    build_asia,
)  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch official UN Comtrade subscription monthly data")
    parser.add_argument("--root", type=Path, default=Path("data"), help="data directory")
    parser.add_argument("--start", default="2017-01")
    parser.add_argument("--end", default="2026-10")
    parser.add_argument(
        "--reporters", nargs="+", choices=sorted(GLOBAL_REPORTERS), default=list(DEFAULT_REPORTERS)
    )
    parser.add_argument("--products", nargs="+", default=PRODUCTS + PROXIES, help="HS6 code(s)")
    parser.add_argument("--vintage", help="reuse this vYYYYMMDD_HHMMSS cache for resumability")
    parser.add_argument("--sleep", type=float, default=1.2, help="seconds between successful requests")
    parser.add_argument(
        "--max-calls", type=int, help="bounded subscription calls, useful for smoke tests"
    )
    parser.add_argument("--include-china", action="store_true", help="Include UN reporter 156")
    args = parser.parse_args()
    if args.include_china and "CN" not in args.reporters:
        args.reporters.append("CN")
    manifest = build_asia(
        args.root,
        start=args.start,
        end=args.end,
        reporters=args.reporters,
        products=args.products,
        vintage=args.vintage,
        sleep_s=max(0.0, args.sleep),
        max_calls=args.max_calls,
    )
    print(
        f"vintage={manifest['vintage']} rows={manifest['rows']} requests={manifest['requests']} flagged={manifest['flagged']} truncated={len(manifest['truncated_responses'])}"
    )
    print(f"parquet={args.root / 'asia' / manifest['vintage'] / 'panel_comtrade_monthly.parquet'}")
    sys.path.insert(0, str(REPO_ROOT))
    from scripts.audit_ingest import audit
    import json

    report = audit(args.root, manifest["vintage"])
    (args.root / "audit").mkdir(exist_ok=True)
    with (args.root / "audit" / "improvement_log.jsonl").open("a", encoding="utf8") as log:
        log.write(json.dumps(report) + "\n")
    print("Missing companies:", report["missing_companies"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
