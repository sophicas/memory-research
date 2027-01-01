"""Reconcile a local context against independently reviewed filing figures."""
import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

FIELDS = ("company", "source", "basis", "metric", "start", "period", "unit", "scope")


BALANCES = {"Total debt", "Noncurrent long-term debt", "Cash", "Inventory",
            "Total assets", "Total liabilities", "Total equity"}


def compare(context, controls):
    """Require one observation per control and allow only stated reporting precision."""
    index = defaultdict(list)
    for row in context["financials"]:
        index[tuple(row.get(k) or "" for k in FIELDS)].append(row)
    results = []
    seen = set()
    for check in controls:
        key = tuple(check[k].strip() for k in FIELDS)
        fields = dict(zip(FIELDS, key))
        balance = fields["metric"] in BALANCES
        if key in seen or any(not v for k, v in fields.items() if k != "start") or bool(fields["start"]) == balance:
            raise ValueError("Duplicate or incomplete filing control")
        seen.add(key)
        end = date.fromisoformat(fields["period"])
        if not balance and end < date.fromisoformat(fields["start"]):
            raise ValueError("Reversed fiscal period")
        if not check["reference"].startswith("https://"):
            raise ValueError("Missing filing reference")
        expected = Decimal(check["expected"])
        precision = Decimal(check["precision"])
        if not expected.is_finite() or not precision.is_finite() or precision < 0:
            raise ValueError("Invalid amount or precision")
        rows = index.get(key, [])
        result = dict(zip(FIELDS, key), reference=check["reference"], expected=str(expected),
                      precision=str(precision), status="ambiguous" if rows else "missing")
        if len(rows) == 1:
            row = rows[0]
            value = row.get("value")
            result.update(filing=row.get("filing"), concept=row.get("concept"), actual=value,
                          inputs=[x["filing"] for x in row.get("cumulative_inputs", [])])
            if fields["metric"] == "Total debt":
                result.update(debt_inputs=row.get("debt_inputs"), includes_finance_leases=row.get("includes_finance_leases"))
            if value is None:
                result["status"] = "missing"
            elif not row.get("filing"):
                result["status"] = "unverified"
            elif check.get("filing") and check["filing"] != row["filing"]:
                result["status"] = "filing_mismatch"
            elif check.get("leases") and check["leases"] != str(row.get("includes_finance_leases")).lower():
                result["status"] = "scope_mismatch"
            elif fields["metric"] == "Total debt" and row.get("calculated") and (
                    not row.get("debt_inputs") or sum(row["debt_inputs"].values()) != value):
                result["status"] = "unverified"
            else:
                actual = Decimal(str(value))
                if not actual.is_finite():
                    raise ValueError("Non-finite observation")
                delta = actual - expected
                result.update(delta=str(delta), status="matched" if abs(delta)*2 <= precision else "mismatch")
        results.append(result)
    if not results:
        raise ValueError("No filing controls supplied")
    return dict(vintage=context["vintage"], counts=dict(Counter(r["status"] for r in results)), rows=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("context", type=Path)
    parser.add_argument("controls", type=Path)
    args = parser.parse_args()
    context = json.loads(args.context.read_text(encoding="utf-8"))
    with args.controls.open(encoding="utf-8-sig", newline="") as stream:
        report = compare(context, csv.DictReader(stream))
    print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
    return int(set(report["counts"]) != {"matched"})


if __name__ == "__main__":
    raise SystemExit(main())
