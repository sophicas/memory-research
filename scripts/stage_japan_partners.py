"""Isolated weekly Japan candidate. No pointers. Retain the entire result encrypted."""
from collections import defaultdict
from datetime import UTC, datetime
import json
import math
from pathlib import Path
import shutil
import tempfile

import pyarrow as pa
import pyarrow.parquet as pq

from scripts.action_data import PRODUCTS, PROXIES
from scripts.review_japan import (
    FILES, GROUP_326, V1_ADDITIONS, V1_CHANGE_DIGEST, change_digest, partner_cells, reconcile,
)
from scripts.rehearse_japan import digest
from scripts.stage_japan import BASE, VINTAGE
from memory_intel.ingestion.japan_trade import trade_tables
from memory_intel.orchestration.jp_trade import release_status
from memory_intel.orchestration.national import PARTNER_VERSION, active_national, normalize
from memory_intel.orchestration.national_audit import validate_world, world_totals

# GitHub artifact 18316208903, run 52934398400. These 634 unresolved lines
# remain outside bilateral panels. Only the four V1_ADDITIONS are remapped.
EXCLUSION_DIGEST = "3849035d8eb4ef02a80c91e18cc37a17e8091fb59ab218cae55276143347eeac"


def check_exclusions(rows):
    counts = defaultdict(int)
    for r in rows:
        counts[r["month"], r["flow"], r["native_code"][:6], r["partner_native"], r["partner_name"]] += 1
    fingerprint = change_digest([list(k) + [count] for k, count in counts.items()])
    if fingerprint != EXCLUSION_DIGEST:
        raise ValueError("Unresolved partner inventory differs from archived exclusions")
    return fingerprint


def read_rates(path):
    rates = {}
    for row in pq.read_table(path).to_pylist():
        key = row["month"], row["currency"]
        rate = row["usd_per_unit"]
        if key in rates or not math.isfinite(rate) or rate <= 0:
            raise ValueError("Duplicate or invalid monthly FX")
        rates[key] = rate
    return rates


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate manifest field")
    return obj


def check_inventory(source):
    manifest = json.loads((source / "manifest.json").read_text(), object_pairs_hook=unique_fields)
    expected = {"manifest.json"}
    for key in manifest:
        reporter, date = key.split("_")
        if reporter not in ("US", "JP") or len(date) != 6 or not date.isdigit():
            raise ValueError("Unexpected national manifest key")
        expected.update(f"{kind}_{reporter}_{date[:4]}-{date[4:]}.parquet" for kind in ("panel", "detail"))
    if ({p.name for p in source.iterdir()} != expected
            or any(p.is_symlink() or not p.is_file() for p in source.iterdir())):
        raise ValueError("Unexpected weekly national inventory")
    return manifest


def index(rows, fields):
    result = {}
    for row in rows:
        key = tuple(row[f] for f in fields)
        if key in result:
            raise ValueError("Duplicate declaration")
        result[key] = row
    return result


def extend(table, current, additions, fields):
    """Keep legacy derived labels intact. Require exact agreement on all native fields."""
    old = index(table.to_pylist(), fields)
    fresh = index(current, fields)
    extra = index(additions, fields)
    if old.keys() & extra.keys() or old.keys() | extra.keys() != fresh.keys():
        raise ValueError("Missing or unexpected partner keys")
    for key, row in (old | extra).items():
        expected = fresh[key]
        if "label" in expected and key in old:
            expected = dict(expected, label=row["label"])
        if row != expected:
            raise ValueError("Unrelated partner drift or inconsistent addition")
    if not additions:
        return table
    appended = pa.Table.from_pylist(additions, schema=table.schema)
    if appended.to_pylist() != additions:
        raise ValueError("Lossy partner conversion")
    return pa.concat_tables([table, appended])


def build_month(month, rows, rates, panel, detail, stats, worlds, reported):
    if (PARTNER_VERSION != 2 or stats["partner_version"] != 1 or stats["reexports"] != 0
            or stats["panel"] != len(panel) or stats["detail"] != len(detail)
            or stats["imports"] != panel["flow"].to_pylist().count("import")
            or stats.get("publication") != release_status(month)):
        raise ValueError("Inconsistent frozen manifest")
    validate_world(stats, panel.to_pylist())
    cells = partner_cells(rows)
    expected = {(month, f, h) for f in ("export", "import") for h in PRODUCTS + PROXIES}
    if cells.keys() != expected or worlds.keys() != expected:
        raise ValueError("Incomplete Japanese coverage")
    for row in rows:
        if (row["valuation"] != {"export": "FOB", "import": "CIF"}[row["flow"]]
                or not isinstance(row["native_label"], str) or row.get("reexport")):
            raise ValueError("Invalid native evidence")
    current, children, rex, excluded = normalize(rows, rates)
    added = [r for r in rows if r["partner_native"] in V1_ADDITIONS]
    parents, declarations, other, lost = normalize(added, rates)
    if (rex or other or lost or len(children) + len(excluded) != len(rows)
            or any(not math.isfinite(r["usd"]) for r in current + children)
            or stats["excluded"] != len(excluded) + len(added)
            or any(r["reason"] != "unmapped_or_aggregate" or
                   (r["partner_native"] == GROUP_326[0] and r["partner_name"] != GROUP_326[1])
                   for r in excluded)
            or any(r["partner_native"] in ("50326", "50622") for r in children)
            or any(r["partner"] != V1_ADDITIONS[r["partner_native"]] for r in declarations)):
        raise ValueError("Unexpected mapping, exclusion or missing FX")
    evidence = [dict(month=month, flow=r["flow"], product=r["native_code"][:6],
                     code=r["partner_native"], partner=r["partner"],
                     native_code=r["native_code"], yen=int(r["amount"])) for r in declarations]
    keys = ("month", "flow", "product", "code", "partner", "native_code")
    if index(evidence, keys) != index(reported, keys):
        raise ValueError("Declaration key or yen differs from weekly review")
    panel = extend(panel, current, parents, ("month", "flow", "hs6", "partner"))
    detail = extend(detail, children, declarations, ("month", "flow", "native_code", "partner"))
    mapped = defaultdict(dict)
    for r in panel.to_pylist():
        mapped[month, r["flow"], r["hs6"]][r["partner"]] = int(r["native_value"])
    controls = []
    for key, records in sorted(cells.items()):
        check = reconcile(records, mapped[key], worlds[key])
        if not check["all_rows_match_world"] or check["status"] not in ("both_zero", "within_tolerance"):
            raise ValueError("Current partner or World mismatch")
        controls.append(dict(month=month, flow=key[1], hs6=key[2], world=worlds[key],
                             bilateral=sum(mapped[key].values()), **check))
    updated = dict(stats, partner_version=PARTNER_VERSION, panel=len(panel), detail=len(detail),
                   imports=panel["flow"].to_pylist().count("import"), excluded=len(excluded),
                   world_checks=world_totals(panel.to_pylist(), detail.to_pylist(), excluded))
    validate_world(updated, panel.to_pylist())
    return panel, detail, updated, dict(additions=evidence, excluded=excluded, controls=controls)


class Candidate:
    def __init__(self, root, source, fx):
        self.root = root
        self.folder = root / "national" / datetime.now(UTC).strftime("v%Y%m%d_%H%M%S")
        self.manifest = check_inventory(source)
        shutil.copytree(source, self.folder)
        shutil.copyfile(fx, self.folder / "fx_rates.parquet")
        self.rates = read_rates(self.folder / "fx_rates.parquet")
        self.years = {}
        self.changes = []

    def add_year(self, year, cells, worlds, report):
        export, imports, last = FILES[year]
        months = [f"{year}-{i:02}" for i in range(1, last + 1)]
        if (year in self.years or report["year"] != year or cells.keys() != worlds.keys()
                or index(report["comparisons"], ("month", "flow", "product")).keys() != cells.keys()
                or any((r["month"], r["flow"], r["native_code"][:6]) != k
                       for k, records in cells.items() for r in records)
                or {k[0] for k in cells} != set(months)
                or [(f["flow"], f["id"]) for f in report["files"]] != [("export", export), ("import", imports)]):
            raise ValueError("Inconsistent weekly inputs")
        evidence = dict(files=report["files"], tables=dict(zip(("export", "import"), trade_tables(year))),
                        months={})
        for month in months:
            key = "JP_" + month.replace("-", "")
            paths = [self.folder / f"{kind}_JP_{month}.parquet" for kind in ("panel", "detail")]
            rows = [r for k, records in cells.items() if k[0] == month for r in records]
            reported = []
            for cell in report["comparisons"]:
                if cell["month"] != month:
                    continue
                for a in cell.get("mapping_additions", []):
                    self.changes.append([month, cell["flow"], cell["product"], a["code"], a["partner"], a["rows"]])
                    if a["rows"] != len(a["declarations"]):
                        raise ValueError("Wrong declaration count")
                    reported.extend(dict(month=month, flow=cell["flow"], product=cell["product"],
                                         code=a["code"], partner=a["partner"], **d) for d in a["declarations"])
            panel, detail, self.manifest[key], audit = build_month(
                month, rows, self.rates, *(pq.read_table(p) for p in paths), self.manifest[key],
                {k: v for k, v in worlds.items() if k[0] == month}, reported)
            evidence["months"][month] = audit
            if reported:
                for path, table in zip(paths, (panel, detail)):
                    pq.write_table(table, path, compression="zstd")
                    if not pq.read_table(path).equals(table):
                        raise ValueError("Candidate round trip failed")
        self.years[year] = evidence

    def finish(self, changes):
        additions = [r for year in self.years.values() for m in year["months"].values() for r in m["additions"]]
        unresolved = check_exclusions(r for year in self.years.values()
                                      for m in year["months"].values() for r in m["excluded"])
        # Staging iterates months first, while e-Stat reviews each flow first.
        # Compare the full multiset, including repeated keys and source row counts.
        if (self.years.keys() != FILES.keys() or sorted(self.changes) != sorted(changes)
                or change_digest(changes) != V1_CHANGE_DIGEST or len(changes) != 132
                or len(additions) != 132 or sum(r["yen"] > 0 for r in additions) != 13):
            raise ValueError("Unexpected partner addition scope")
        (self.folder / "manifest.json").write_text(json.dumps(self.manifest, sort_keys=True))
        hashes = {p.name: digest(p)
                  for p in self.folder.iterdir()}
        report = dict(base=VINTAGE, candidate=self.folder.name, fx_base=BASE, years=self.years, files=hashes,
                      exclusion_digest=unresolved, key_digest=V1_CHANGE_DIGEST, declaration_digest=change_digest(
                          [sorted(r.items()) for r in additions]))
        (self.root / "verification.json").write_text(json.dumps(report, sort_keys=True))


def stage(run_review):
    target = Path("jp-partner-candidate")
    source = active_national(Path("data"))
    original = active_national(Path("original"))
    if (target.exists() or target.is_symlink() or not source or source.name != VINTAGE
            or not original or original.name != BASE or not source.samefile(Path("national") / VINTAGE)):
        raise ValueError("Expected isolated destination and pinned weekly archives")
    with tempfile.TemporaryDirectory(dir=".") as temp:
        root = Path(temp) / "candidate"
        candidate = Candidate(root, source, original / "fx_rates.parquet")
        result = run_review(candidate)
        if result:
            return result
        if not (root / "verification.json").is_file():
            raise ValueError("Incomplete candidate")
        root.rename(target)
    return 0
