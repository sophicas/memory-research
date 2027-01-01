"""Offline comparison of two extracted national and context data roots."""
import argparse
import json
from pathlib import Path
import sys
from datetime import UTC, datetime

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from memory_intel.orchestration.revisions import compare


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    args = parser.parse_args()
    output = ROOT / "data/audit/revisions" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    report = compare(args.previous, args.current, output)
    print(json.dumps(report, indent=2))
    print("Private audit", output)
    if report["disclosures"]["history_losses"]:
        raise SystemExit("Taiwan disclosure history missing. Inspect the revision report.")
    if report["lost_trade_records"]:
        raise SystemExit("Historical records missing. Inspect the revision report.")
