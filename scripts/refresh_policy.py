#!/usr/bin/env python3
"""Refresh the official policy/export-controls timeline.

Live network access is opt-in.  The script stores immutable raw responses under
``data/raw`` and an active normalized file under ``data/policy``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from memory_intel.orchestration.policy import refresh_policy  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default=str(REPO_ROOT / "data"), type=Path)
    parser.add_argument("--baseline", type=Path, help="Previously accepted data root")
    parser.add_argument("--allow-live", action="store_true", help="opt in to official HTTP requests")
    args = parser.parse_args()
    if not args.allow_live:
        parser.error("refusing network access without --allow-live")
    try:
        result = refresh_policy(args.data_dir, allow_live=True, baseline=args.baseline)
    except Exception as exc:
        print(json.dumps({"status": "error", "error": f"{type(exc).__name__}: {exc}"}), file=sys.stderr)
        return 1
    print(json.dumps({
        "status": "ok" if result["policy"] else "unavailable",
        "vintage": result["vintage"],
        "data_label": result["data_label"],
        "event_count": len(result["policy"]),
        "retained": result.get("retained"),
        "unavailable": result["unavailable"],
    }, indent=2))
    return 0 if result["policy"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
