"""Audit a manually downloaded Taiwan reference CSV. Never fetch or promote data."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from memory_intel.ingestion.adapters.taiwan import audit_reference, ram_checkpoint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=int, choices=[5971, 6053])
    parser.add_argument("csv", type=Path)
    parser.add_argument("--encoding", choices=["utf-8-sig", "cp950"], default="utf-8-sig")
    args = parser.parse_args()
    result = audit_reference(args.csv.read_bytes(), args.dataset, args.encoding)
    missing_codes = []
    if args.dataset == 5971:
        result["ram_checkpoint"] = ram_checkpoint(result["records"])
        missing_codes = [row["code"] for row in result["ram_checkpoint"]["codes"] if not row["present"]]
    issues = [r["period"] for r in result["records"] if r.get("missing") or any(
        value != 0 for value in r.get("residual_twd", {}).values()
    )]
    print(json.dumps(dict(result, review_months=issues, missing_codes=missing_codes), indent=2))
    return 1 if issues or result["missing_months"] or missing_codes else 0


if __name__ == "__main__":
    raise SystemExit(main())
