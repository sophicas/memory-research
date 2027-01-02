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

# Run 52934398400, japan-comparisons artifact 18316208903. These
# previously excluded identities became resolvable in partner version 2.
V1_ADDITIONS = {"50317": "TC", "50332": "VG", "50335": "KN", "50548": "RE"}
V1_CHANGE_DIGEST = "6dc5945edb5f7a0a0098662a3b5363d096d227f6c36bd03a47ea9a2996548e49"


def archive_comparison(rows, archived, world):
    """Audit the frozen v1 snapshot and the current resolver independently."""
    current = reconcile(rows, archived, world)
    original, additions = [], defaultdict(list)
    for row in rows:
        code = row["partner_native"]
        partner = V1_ADDITIONS.get(code)
        if partner and resolve_partner(row) == partner:
            additions[code, partner].append(dict(native_code=row["native_code"], yen=int(row["amount"])))
        else:
            original.append(row)
    if not additions:
        return current
    frozen = reconcile(original, archived, world)
    changes = [dict(code=code, partner=partner, rows=len(records), declarations=records)
               for (code, partner), records in sorted(additions.items())]
    current.update(archive_status=frozen["status"], mapping_additions=changes)
    # Preserve the strict comparison in the report. A changed archived value,
    # missing partner, or unexplained world residual still fails the audit.
    if (current["partner_mismatches"] != len(changes) or not current["all_rows_match_world"]
            or any(item["partner"] in archived for item in changes)):
        current["archive_status"] = "partner_mismatch"
    return current


def change_digest(changes):
    return hashlib.sha256(json.dumps(sorted(changes), separators=(",", ":")).encode()).hexdigest()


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


def review(folder, year, client, registry, *, frozen=False, candidate=None):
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
    worlds = {}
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
        worlds.update(values)
        report["files"].append(dict(flow=flow, id=file_id, sha256=hashlib.sha256(raw).hexdigest()))
        for i in range(1, last + 1):
            month = f"{year}-{i:02}"
            for hs in products:
                key = month, flow, hs
                compare_cell = archive_comparison if frozen else reconcile
                result = compare_cell(cells.get(key, []), observed.get(key, {}), values.get(key))
                report["comparisons"].append(dict(month=month, flow=flow, product=hs, **result))
    if candidate is not None:
        candidate.add_year(year, cells, worlds, report)
    return report


def main():
    if "--stage-partners" in sys.argv:
        if sys.argv[1:] != ["all", "--weekly-archive", "--stage-partners"]:
            raise ValueError("Partner staging requires all --weekly-archive --stage-partners")
        from scripts.stage_japan_partners import stage
        return stage(run_review)
    return run_review()


def run_review(candidate=None):
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if registry.get_source_config("trade_jp_estat").is_blocked:
        raise PermissionError("Source disabled")
    folder, = Path("national").glob("v*")
    frozen = "--weekly-archive" in sys.argv[2:]
    changes = []
    if frozen:
        from scripts.stage_japan import VINTAGE
        if folder.name != VINTAGE or sys.argv[1] != "all" or os.getenv("CHECK_JP_PARTNERS") == "true":
            raise ValueError("Frozen partner review requires the full weekly archive")
        manifest = json.loads((folder / "manifest.json").read_text())
        for year, (_, _, last) in FILES.items():
            for month in range(1, last + 1):
                if manifest[f"JP_{year}{month:02}"]["partner_version"] != 1:
                    raise ValueError("Unexpected archived partner version")
    failed = False
    positive = 0
    with httpx.Client(timeout=90) as client:
        years = sorted(FILES, reverse=True) if sys.argv[1] == "all" else [int(sys.argv[1])]
        if os.getenv("CHECK_JP_PARTNERS") == "true":
            if os.getenv("CHECK_FRANCE_FIELDS") == "true":
                raise ValueError("Select one field review mode")
            years = [y for y in years if FILES[y][2] == 12]
            if not years:
                raise ValueError("Field review requires a full year")
        for year in years:
            report = review(folder, year, client, registry, frozen=frozen, candidate=candidate)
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
            if frozen:
                counts = Counter(r.get("archive_status", r["status"]) for r in report["comparisons"])
                print(year, "frozen archive", dict(counts))
                changes.extend([r["month"], r["flow"], r["product"], a["code"], a["partner"], a["rows"]]
                               for r in report["comparisons"] for a in r.get("mapping_additions", []))
                positive += sum(d["yen"] > 0 for r in report["comparisons"]
                                for a in r.get("mapping_additions", []) for d in a["declarations"])
            if "france" in report:
                fields = report["france"]
                failed |= any(not r["agrees"] for r in fields["months"])
                failed |= any(r["agrees"] is False for r in fields["annual"].values())
            failed |= bool(set(counts) - {"within_tolerance", "both_zero"})
    if frozen:
        if change_digest(changes) != V1_CHANGE_DIGEST:
            raise ValueError("Partner changes differ from the independently reviewed v1 exclusions")
        if candidate is not None and not failed:
            candidate.finish(changes)
        message = (f"Japan: {len(changes)} known partner additions ({positive} positive, "
                   f"{len(changes)-positive} reported zeros) still require a new data vintage. "
                   "The frozen archive comparison does not certify current partner coverage.")
        print(message)
        if os.getenv("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as output:
                print(message, file=output)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
