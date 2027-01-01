"""Compare archived Japanese panels to e-Stat commodity files without promotion."""
from collections import Counter, defaultdict
from functools import partial
import tempfile
import hashlib
import json
import os
from pathlib import Path
import sys

import httpx
import pyarrow.parquet as pq

from scripts.action_data import PRODUCTS, PROXIES, bootstrap
from scripts.watch_publications import fetch
from memory_intel.orchestration.jp_trade import japan_months
from memory_intel.orchestration.national import resolve_partner
from scripts.review_world import compare
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.jp_world import FILES, parse_values


# Japan Customs statistical territory 326 covers multiple islands. Never allocate it
# to any single ISO economy. https://www.customs.go.jp/toukei/sankou/dgorder/a1.htm
GROUP_326 = ("50326", "326_蘭領アンティール")


def partner_cells(rows):
    cells = defaultdict(list)
    seen = set()
    for row in rows:
        native = row["native_code"]
        key = row["month"], row["flow"], native[:6]
        identity = key, native, row["partner_native"]
        if (row["reporter"] != "JP" or row["source_id"] != "trade_jp_estat"
                or row["currency"] != "JPY" or len(native) != 9 or not native.isdigit()
                or row["amount"] < 0 or int(row["amount"]) != row["amount"] or identity in seen):
            raise ValueError("Duplicate or invalid e-Stat declaration")
        seen.add(identity)
        cells[key].append(row)
    return cells


def reconcile(rows, archived, world):
    """Retain bilateral differences and require exact agreement for each archived partner."""
    mapped = defaultdict(int)
    labels = Counter()
    residual = excluded = 0
    for row in rows:
        label = row["partner_native"], row["partner_name"]
        partner = resolve_partner(row)
        amount = int(row["amount"])
        if label == GROUP_326:
            if partner:
                raise ValueError("Grouped territory overlaps an ISO partner")
            residual += amount
        elif partner and partner != "JP":
            mapped[partner] += amount
            continue
        excluded += amount
        labels[label] += 1
    bilateral = sum(archived.values()) if archived else None
    raw_status, raw_pct = compare(bilateral, world)
    status, pct = compare(bilateral + residual if archived else None, world)
    changed = sum(mapped.get(p) != archived.get(p) for p in mapped.keys() | archived.keys())
    if changed:
        status = "partner_mismatch"
    return dict(status=status, difference_pct=pct, bilateral_status=raw_status,
                bilateral_difference_pct=raw_pct, exact=bool(archived) and bilateral + residual == world,
                partners_checked=len(archived), partner_mismatches=changed,
                all_rows_match_world=bool(rows) and sum(mapped.values()) + excluded == world,
                excluded=[dict(code=k[0], label=k[1], rows=n, eligible=k == GROUP_326)
                          for k, n in sorted(labels.items())])


def fetch_cells(registry, client, months, products):
    adapter = registry.create_adapter("trade_jp_estat")
    try:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bootstrap(root, months, True)
            return partner_cells(japan_months(root, adapter, partial(fetch, client), months, products))
    except Exception as exc:
        # Suppress request URLs containing the e-Stat app ID.
        raise RuntimeError("Partner verification failed: " + type(exc).__name__) from None


def commodity_file(client, file_id):
    raw = fetch(client, "https://www.e-stat.go.jp/en/stat-search/file-download",
                {"fileKind": "1", "statInfId": file_id})
    if not raw:
        raise ValueError("No Japanese commodity file returned")
    return raw


def review(folder, year, client, registry):
    export, imports, last = FILES[year]
    report = {"year": year, "files": [], "comparisons": []}
    observed = defaultdict(dict)
    products = PRODUCTS + PROXIES
    fields_only = os.getenv("CHECK_JP_PARTNERS") == "true"
    for i in range(1, last + 1):
        month = f"{year}-{i:02}"
        rows = pq.read_table(folder / f"panel_JP_{month}.parquet",
                             columns=["partner", "reporter", "source_id", "month", "flow", "hs6",
                                      "valuation", "native_currency", "native_value"])
        for row in rows.to_pylist():
            direction = row["flow"]
            if (row["month"] != month or row["native_currency"] != "JPY" or row["reporter"] != "JP"
                    or row["source_id"] != "trade_jp_estat"
                    or row["valuation"] != {"import": "CIF", "export": "FOB"}[direction]
                    or row["native_value"] < 0 or int(row["native_value"]) != row["native_value"]):
                raise ValueError("Incompatible national panel")
            partners = observed[month, direction, row["hs6"]]
            if row["hs6"] not in products or row["partner"] in partners:
                raise ValueError("Unexpected product or duplicate archived partner")
            partners[row["partner"]] = int(row["native_value"])
    if fields_only or (os.getenv("CHECK_FRANCE_FIELDS") == "true" and year <= 2020):
        from scripts.japan_fields import inspect_fields
        from memory_intel.ingestion.japan_trade import trade_tables

        months = [f"{year}-{i:02}" for i in range(1, 13)]
        archive = defaultdict(dict)
        for month in months:
            for partner, yen in observed[month, "export", "854232"].items():
                archive[partner][month] = yen
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            try:
                bootstrap(root, months)
                meta = root / "estat_metadata" / (trade_tables(year)[0] + ".json")
                fields = inspect_fields(
                    json.loads(meta.read_text(encoding="utf8")), registry.create_adapter("trade_jp_estat"),
                    partial(fetch, client), year, archive if fields_only else archive["FR"],
                    all_partners=fields_only)
            except Exception as exc:
                raise RuntimeError("Japan field check failed: " + type(exc).__name__) from None
        if fields_only:
            return dict(year=year, **fields)
        report["france"] = fields
    cells = fetch_cells(registry, client, [f"{year}-{i:02}" for i in range(1, last + 1)], products)
    for flow, file_id in [("export", export), ("import", imports)]:
        raw = commodity_file(client, file_id)
        print(year, flow, file_id, len(raw), flush=True)
        try:
            values = parse_values(raw, year, flow, products, last)
        except ValueError:
            # Report schema only, never trade values.
            header = raw.splitlines()[0][:300].decode("ascii", errors="replace") if raw else ""
            if "Year" in header and "HS" in header:
                print("Header", repr(header), flush=True)
            raise
        report["files"].append(dict(flow=flow, id=file_id, sha256=hashlib.sha256(raw).hexdigest()))
        for i in range(1, last + 1):
            month = f"{year}-{i:02}"
            for hs in products:
                key = month, flow, hs
                result = reconcile(cells.get(key, []), observed.get(key, {}), values.get(key))
                report["comparisons"].append(dict(month=month, flow=flow, product=hs, **result))
    return report


def main():
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if registry.get_source_config("trade_jp_estat").is_blocked:
        raise PermissionError("Source disabled")
    folder, = Path("national").glob("v*")
    failed = False
    with httpx.Client(timeout=90) as client:
        years = sorted(FILES, reverse=True) if sys.argv[1] == "all" else [int(sys.argv[1])]
        if os.getenv("CHECK_JP_PARTNERS") == "true":
            if os.getenv("CHECK_FRANCE_FIELDS") == "true":
                raise ValueError("Select one field review mode")
            years = [y for y in years if FILES[y][2] == 12]
            if not years:
                raise ValueError("Field review requires a full year")
        for year in years:
            report = review(folder, year, client, registry)
            encoded = json.dumps(report, indent=2, ensure_ascii=False)
            if os.environ["JAPAN_ESTAT_APP_ID"] in encoded:
                raise ValueError("Unsafe diagnostics")
            Path(f"comparison-{year}.json").write_text(encoded, encoding="utf8")
            if "partners" in report:
                failed |= not report["partners"] or bool(report["archive_only"])
                for partner in report["partners"].values():
                    failed |= any(not r["agrees"] for r in partner["months"])
                    failed |= any(r["agrees"] is False for r in partner["annual"].values())
                print(year, "partners", len(report["partners"]), flush=True)
                continue
            counts = Counter(r["status"] for r in report["comparisons"])
            print(year, dict(counts), "exact", sum(r["exact"] for r in report["comparisons"]))
            if "france" in report:
                fields = report["france"]
                failed |= any(not r["agrees"] for r in fields["months"])
                failed |= any(r["agrees"] is False for r in fields["annual"].values())
            failed |= bool(set(counts) - {"within_tolerance", "both_zero"})
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
