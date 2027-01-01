"""Audit Hong Kong HS6 by origin (imports) or consignment (exports).

Trade-IDDS API specification, Annex 1 and example 1:
https://tradeidds.censtatd.gov.hk/MetadataLink/ApiSpec/API_eng.pdf
No raw records, trade values or national release artifacts are published.
"""
from collections import defaultdict
from datetime import datetime
import hashlib
import json
import math
import re
from pathlib import Path
import sys

import httpx

from scripts.action_data import PRODUCTS, PROXIES
from scripts.watch_publications import fetch
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.national import historical_fx


def grouped(partner):
    # Retain own-origin returns, residuals and ambiguous geographies only in controls.
    return partner in {"HK", "FM"} or partner.startswith("X") or not re.fullmatch("[A-Z]{2}", partner)


def query(adapter, get, start, end, mode, hs, world):
    axis = "co" if mode == "1" else "cc"
    url, params, headers = adapter.build_request(
        period_start=start, period_end=end, trade_type=mode, code=hs)
    if not world:
        params.update({axis + "class": "C", axis: "ALL"})
    raw = get(url, params, headers)
    payload = json.loads(raw)
    items = payload.get("dataSet") or []
    rows = adapter.parse(raw, world_only=world, partner_axis=axis,
                         allow_unitless_missing=True)
    result = defaultdict(dict)
    for row, item in zip(rows, items, strict=True):
        month = row["period_native"]
        partner = row["partner_code_native"]
        amount = row["value"]
        if (not start <= month <= end or row["frequency"] != "M"
                or row["statistic_native"].lower() != "vcm"
                or str(row["trade_type_native"]) != mode or str(row["product_code_native"]) != hs
                or (amount is not None and row["value_unit"].replace(" ", "") != "HK$'000")
                or (not world and partner in {"ALL", "W00", "WORLD"})
                or partner in result[month]
                or amount is not None and (amount < 0 or not math.isfinite(amount))):
            raise ValueError(f"Unexpected or duplicate Hong Kong observation {month} {partner} "
                             f"{row['frequency']} {row['statistic_native']} {row['value_unit']} "
                             f"{row['product_code_native']} {row['trade_type_native']}")
        datetime.strptime(month, "%Y%m")
        notes = item.get("cellfootnoteEN") or []
        if notes == ["- Nil record for value"] and amount is None:
            value = "nil"
        elif notes == ["@T Value less than HK$ 500"] and amount in (None, 0):
            value = "below_500"
        elif notes or amount is None:
            value = None
        else:
            value = amount * 1000
        result[month][partner] = value
    return result, hashlib.sha256(raw).hexdigest()


def compare(parts, total):
    if total == "nil" and parts and all(v == "nil" for v in parts.values()):
        return "nil_only"
    if not isinstance(total, (int, float)) or not parts or any(x is None for x in parts.values()):
        return "incomplete"
    reported = [v for v in parts.values() if isinstance(v, (int, float))]
    if not reported:
        return "incomplete"
    subtotal = sum(reported)
    small = sum(v == "below_500" for v in parts.values())
    if small:
        # Both ends must pass. Do not impute a midpoint or zero to a censored cell.
        worst = max(abs(subtotal - total), abs(subtotal + small * 500 - total))
        return "bounded_within_one_percent" if worst <= total * 0.01 else "threshold_review"
    gap = abs(subtotal - total)
    if not gap:
        return "exact"
    if gap > total * 0.01:
        return "outside_tolerance"
    return "within_one_percent"


def review(adapter, get, start, end, hs, rates):
    periods = [f"{start[:4]}{m:02}" for m in range(int(start[4:]), int(end[4:]) + 1)]
    for mode in ("1", "2", "3"):
        print(start, end, hs, mode, flush=True)
        world, whash = query(adapter, get, start, end, mode, hs, True)
        split, shash = query(adapter, get, start, end, mode, hs, False)
        for period in periods:
            month = period[:4] + "-" + period[4:]
            partners = split.get(period, {})
            status = compare(partners, world.get(period, {}).get("W00"))
            # Annex 1 groups Micronesia with Palau and uses XA–XH for residuals.
            groups = sorted(p for p in partners if grouped(p))
            yield dict(month=month, hs6=hs, mode=mode, status=status, groups=groups,
                       numeric=sum(isinstance(x, (int, float)) for x in partners.values()),
                       nil=sum(x == "nil" for x in partners.values()),
                       below_500=sum(x == "below_500" for x in partners.values()),
                       suppressed=sum(x is None for x in partners.values()),
                       fx=(month, "HKD") in rates, world_sha256=whash, split_sha256=shash)


def main(start, end, product):
    first, last = (datetime.strptime(x, "%Y-%m") for x in (start, end))
    if first.year != last.year or first > last or first.year < 2010:
        raise ValueError("Specify a chronological range within one year")
    products = PRODUCTS + PROXIES
    if product != "all" and product not in products:
        raise ValueError("Unsupported product")
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if any(registry.get_source_config(s).is_blocked for s in ("trade_hk_csd", "fx_ecb")):
        raise PermissionError("Source disabled")
    adapter = registry.create_adapter("trade_hk_csd")
    failed = False
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        def get(*args):
            return fetch(client, *args)
        rates = historical_fx(registry, get, start, end, {"HKD"})
        client.get("https://tradeidds.censtatd.gov.hk/").raise_for_status()
        for hs in products if product == "all" else (product,):
            rows = list(review(adapter, get, first.strftime("%Y%m"), last.strftime("%Y%m"), hs, rates))
            Path(f"hk-review-{hs}.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
            failed |= any(not r["fx"] or r["status"] not in ("exact", "within_one_percent",
                               "bounded_within_one_percent", "nil_only") for r in rows)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
