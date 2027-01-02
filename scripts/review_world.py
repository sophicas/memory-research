"""Read-only native currency reconciliation. Never stage source rows or amounts."""
from collections import Counter
from functools import partial
import json
import math
import os
from pathlib import Path
import sys
import tempfile

import httpx

from scripts.action_data import bootstrap, months, SOURCES
from scripts.watch_publications import fetch
from memory_intel.core.publication_dates import default_publication_month
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.asia import PRODUCTS, PROXIES
from memory_intel.orchestration.jp_trade import japan_month
from memory_intel.orchestration.national import historical_fx, normalize
from memory_intel.orchestration.national_audit import world_totals
from memory_intel.orchestration.us_trade import census_month


def census_total(adapter, get, month, flow, product):
    """Census defaults to all countries when neither country field is requested."""
    code, value = {"import": ("I_COMMODITY", "GEN_VAL_MO"),
                   "export": ("E_COMMODITY", "ALL_VAL_MO")}[flow]
    body = get(*adapter.build_request(flow=flow + "s", hs_code=product,
                                      time_period=month, get_fields=(code, value)))
    if not body:
        return None
    matrix = json.loads(body)
    if len(matrix) != 2 or len(matrix[0]) != len(matrix[1]):
        raise ValueError("Expected exactly one national total")
    row, = adapter.parse(body)
    if (row[code] != product or row["time"] != month
            or any(k in row for k in ("CTY_CODE", "CTY_NAME"))):
        raise ValueError("Invalid aggregate dimensions")
    if row[value] in (None, ""):
        return None
    amount = float(row[value])
    if not math.isfinite(amount) or amount < 0:
        raise ValueError("Invalid aggregate value")
    return amount


def compare(observed, world):
    if world is None:
        return "world_unavailable", None
    if observed is None:
        return "bilateral_unavailable", None
    if world == 0:
        return ("both_zero" if observed == 0 else "zero_world_mismatch"), None
    difference = observed - world
    return ("within_tolerance" if abs(difference) <= world * 0.01 else "outside_tolerance",
            round(100 * difference / world, 5))


def diagnose(root, registry, get, reporter, month, products):
    adapter = registry.create_adapter(SOURCES[reporter])
    if adapter.config.is_blocked:
        raise PermissionError("Blocked source")
    if reporter == "JP":
        if registry.get_source_config("fx_boj").is_blocked:
            raise PermissionError("Blocked FX")
        bootstrap(root, [month], True)
        rates = historical_fx(registry, get, month, month, {"JPY"})
        rows = japan_month(root, adapter, get, month, products)
    else:
        rates = {}
        rows = (row for code in products for row in census_month(adapter, get, month, code))
    panel, detail, _, excluded = normalize(rows, rates)
    if not panel or any(x["reason"] == "missing_fx" for x in excluded):
        raise ValueError("No comparable declarations")
    checks = {(r["flow"], r["hs6"]): r for r in world_totals(panel, detail, excluded)}
    results = []
    for product in products:
        for flow in ("import", "export"):
            row = checks.get((flow, product), {})
            total = (census_total(adapter, get, month, flow, product)
                     if reporter == "US" else row.get("world"))
            status, pct = compare(row.get("bilateral"), total)
            results.append(dict(product=product, flow=flow, status=status, difference_pct=pct,
                                embedded=row.get("status", "absent")))
    labels = Counter((str(r["partner_native"]), str(r["partner_name"])) for r in excluded)
    return dict(reporter=reporter, month=month, comparisons=results,
                excluded=[dict(code=k[0], label=k[1], rows=count) for k, count in sorted(labels.items())])


def resolve_month(arg=None, *, now=None):
    value = (arg or "").strip()
    if value:
        months(value, value, now=now)
        return value
    return default_publication_month((SOURCES["US"], SOURCES["JP"]), now=now)


def main():
    month = resolve_month(sys.argv[1] if len(sys.argv) > 1 else None)
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    failed = False
    with tempfile.TemporaryDirectory() as temp, httpx.Client(timeout=120) as client:
        for reporter in ("US", "JP"):
            if reporter == "JP" and month < "2017-01":
                continue
            try:
                result = diagnose(Path(temp), registry, partial(fetch, client), reporter, month, PRODUCTS + PROXIES)
                encoded = json.dumps(result, indent=2)
                if any(os.getenv(k) and os.environ[k] in encoded for k in ("US_CENSUS_API_KEY", "JAPAN_ESTAT_APP_ID")):
                    raise ValueError("Unsafe diagnostics")
                Path(f"review-{reporter}.json").write_text(encoded, encoding="utf8")
                counts = Counter(r["status"] for r in result["comparisons"])
                print(reporter, month, dict(counts), "excluded labels", len(result["excluded"]))
                failed |= bool(set(counts) - {"within_tolerance", "both_zero", "world_unavailable"})
            except Exception as exc:
                print(reporter, type(exc).__name__)
                failed = True
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
