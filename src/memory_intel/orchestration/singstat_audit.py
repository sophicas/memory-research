"""Native-value checks for SingStat T010001. One month and HS6 per invocation."""
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import json
import re

from .wave1 import SINGSTAT_REGIONS, parse_singstat_period


def metadata(raw):
    records = json.loads(raw.decode("utf-8-sig"))["Data"]["records"]
    if isinstance(records, list):
        records, = records
    note = records.get("footnote", "")
    if (records.get("id") != "T010001" or records.get("frequency", "").lower() != "monthly"
            or records.get("uoM", "").lower() != "thousand dollars"
            or not re.search(r"AHTN\)?\s+2022\b", note, re.I)):
        raise ValueError(f"Unverified T010001 metadata: {records.get('id')}, {records.get('frequency')}, "
                         f"{records.get('uoM')}, {str(note)[:200]}")
    start, end = (parse_singstat_period(records.get(key)) for key in ("startPeriod", "endPeriod"))
    if not start or not end or start > end:
        raise ValueError("Invalid SingStat publication window")
    return dict(first=start, last=end, classification="AHTN2022",
                updated=records.get("dataLastUpdated"), sha256=hashlib.sha256(raw).hexdigest())


def balance(total, parts):
    """Do not fill missing components. Count decimal discrepancies separately."""
    if total is None or not parts or any(v is None for v in parts):
        return "incomplete"
    difference = abs(sum(parts) - total)
    if not difference:
        return "exact"
    # Each amount is stated in thousands of SGD. Require both a narrow absolute
    # allowance for displayed precision and a 1% relative limit.
    if difference <= min(Decimal("0.01") * total, Decimal(len(parts) + 1) / 2):
        return "within_tolerance"
    return "mismatch"


def discrepancy(market, code, test, total, parts):
    # Preserve only the size of the reconciliation residual. Never impute an
    # unpublished component or treat a small residual as proof of rounding.
    gap = abs(total - sum(parts))
    return dict(market=market, hs6=code, test=test, components=len(parts),
                delta_sgd=str(gap * 1000), exceeds_one_percent=gap > total / 100,
                whole_thousands=all(v == int(v) for v in [total, *parts]))


def component_checks(rows, discrepancies=None, *, legacy=False):
    by_product = defaultdict(dict)
    by_market = defaultdict(dict)
    for row in rows:
        market = row["partner_name_native"].upper()
        if market in SINGSTAT_REGIONS:
            continue
        code, flow = row["product_code_native"], row["trade_type_native"]
        if not market or not re.fullmatch(r"[0-9]{6}(?:[0-9]{2})?", code):
            raise ValueError("Unexpected SingStat dimensions")
        value = None if row["value"] is None else Decimal(str(row["value"]))
        if value is not None and (not value.is_finite() or value < 0):
            raise ValueError("Invalid SingStat amount")
        group = by_product[market, flow, code[:6]]
        if code in group:
            raise ValueError("Duplicate SingStat component")
        group[code] = value
        if len(code) == 6 and flow != "MERCHANDISE IMPORTS":
            by_market[market, code][flow] = value

    products, exports = Counter(), Counter()
    for (market, flow, hs), parts in by_product.items():
        children = [v for code, v in parts.items() if code != hs]
        status = balance(parts.get(hs), children)
        products[status] += 1
        if status == "mismatch" and discrepancies is not None:
            discrepancies.append(discrepancy(market, hs, flow, parts[hs], children))
    for (market, hs), group in by_market.items():
        total = group.get("MERCHANDISE EXPORTS")
        components = [group[k] for k in ("DOMESTIC EXPORTS", "RE-EXPORTS") if k in group]
        outcome = balance(total, components)
        if len(components) == 1 and outcome == "exact":
            outcome = "single_reported_component"
        # Older manifests allowed a 1% tolerance even if a component was absent.
        # Preserve their counts only when validating an archived manifest.
        if not legacy and len(components) == 1 and outcome in {"mismatch", "within_tolerance"}:
            outcome = "single_component_gap"
        exports[outcome] += 1
        if outcome in {"mismatch", "single_component_gap"} and discrepancies is not None:
            item = discrepancy(market, hs, "exports", total, components)
            if outcome == "single_component_gap":
                item.update(missing="RE-EXPORTS" if "DOMESTIC EXPORTS" in group else "DOMESTIC EXPORTS",
                            signed_delta_sgd=str((total - components[0]) * 1000))
            discrepancies.append(item)
    return {"hs8": dict(products), "exports": dict(exports)}


def needs_review(checks):
    return any(not counts or set(counts) - {"exact", "within_tolerance", "single_reported_component"}
               for counts in checks.values())
