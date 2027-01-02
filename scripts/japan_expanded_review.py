"""Private, read-only Japan expansion audit on a finished weekly candidate."""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from scripts import japan_partner_extension as extension
from scripts.action_data import PRODUCTS, PROXIES
from scripts.review_japan import FILES, V1_ADDITIONS, change_digest, partner_cells, reconcile
from scripts.stage_japan_partners import digest, index, unique_fields

from memory_intel.ingestion.japan_trade import trade_tables
from memory_intel.orchestration.national import resolve_partner

FLOWS = {"export": "FOB", "import": "CIF"}


def _yen(value):
    if type(value) not in (int, float) or value < 0 or (
        isinstance(value, float) and (not value.is_integer() or value >= 2**53)
    ):
        raise ValueError("Invalid exact yen")
    return int(value)


def _month(month, panel, detail, evidence, additions, remaining):
    expected = {(month, f, h) for f in FLOWS for h in PRODUCTS + PROXIES}
    controls = index(evidence["controls"], ("month", "flow", "hs6"))
    cells = partner_cells(detail + evidence["excluded"])
    mapped = defaultdict(dict)
    for row in panel:
        key = row["month"], row["flow"], row["hs6"]
        partner = row["partner"]
        if (key not in expected or row["reporter"] != "JP" or row["native_currency"] != "JPY"
                or row["source_id"] != "trade_jp_estat" or row["valuation"] != FLOWS[key[1]]
                or partner in mapped[key]):
            raise ValueError("Invalid or duplicate Japan panel key")
        mapped[key][partner] = _yen(row["native_value"])
    if controls.keys() != expected or mapped.keys() != expected or cells.keys() != expected:
        raise ValueError("Incomplete or unexpected Japan cells")

    children, first = Counter(), []
    for row in detail:
        key = month, row["flow"], row["native_code"][:6], row["partner"]
        if (row["valuation"] != FLOWS[key[1]] or row.get("reexport")
                or row["partner"] != resolve_partner(row)):
            raise ValueError("Invalid Japan detail identity")
        children[key] += _yen(row["amount"])
        if row["partner_native"] in V1_ADDITIONS:
            first.append(dict(month=month, flow=key[1], product=key[2], code=row["partner_native"],
                              partner=key[3], native_code=row["native_code"], yen=int(row["amount"])))
    fields = ("month", "flow", "native_code", "partner")
    if index(first, fields) != index(evidence["additions"], fields):
        raise ValueError("Initial Japan additions differ from detail")
    if dict(children) != {(*k, p): v for k, partners in mapped.items() for p, v in partners.items()}:
        raise ValueError("Japan panel differs from native detail")

    added, residual, counts = Counter(), Counter(), Counter()
    for row in additions:
        key = month, row["flow"], row["product"]
        partner = row["partner"]
        if (key not in expected or row["native_code"][:6] != key[2]
                or partner in mapped[key] or extension.IDENTITIES[row["code"]][1] != partner):
            raise ValueError("Invalid or conflicting Japan expansion")
        added[*key, partner] += _yen(row["yen"])
        counts[*key, partner] += 1
    for row in remaining:
        key = month, row["flow"], row["native_code"][:6]
        if key not in expected or row["partner_native"] in extension.IDENTITIES:
            raise ValueError("Unexpected remaining exclusion")
        residual[key] += _yen(row["amount"])

    checks = []
    for key in sorted(expected):
        control = controls[key]
        world = _yen(control["world"])
        bilateral = sum(mapped[key].values())
        original = reconcile(cells[key], mapped[key], world)
        if (_yen(control["bilateral"]) != bilateral or not original["all_rows_match_world"]
                or original["status"] not in ("both_zero", "within_tolerance")
                or any(control[name] != value for name, value in original.items())):
            raise ValueError("Japan World control differs from candidate")
        delta = sum(v for k, v in added.items() if k[:3] == key)
        expanded = bilateral + delta
        if world - expanded != residual[key]:
            raise ValueError("Unexplained Japan World residual")
        checks.append(dict(month=month, flow=key[1], hs6=key[2], world=world,
                           bilateral=bilateral, added=delta, expanded=expanded,
                           residual=residual[key], exact=expanded == world))
    groups = [dict(month=m, flow=f, hs6=h, partner=p, yen=v, rows=counts[m, f, h, p])
              for (m, f, h, p), v in sorted(added.items())]
    return groups, checks


def review_expanded(root):
    """Return JSON-ready hypothetical bilateral additions and every World check in yen."""
    root = Path(root)
    path = root / "verification.json"
    fingerprint = digest(path)
    result = extension.compare_csv(root)
    report = json.loads(path.read_text(), object_pairs_hook=unique_fields)
    if digest(path) != fingerprint:
        raise ValueError("Weekly verification changed during review")
    folder = root / "national" / report["candidate"]
    additions, remaining = result["additions"], result["remaining"]
    if (len(additions) != 276 or sum(r["yen"] > 0 for r in additions) != 25
            or len(remaining) != 358):
        raise ValueError("Unexpected Japan expansion inventory")
    groups, checks = [], []
    for year, (export, imports, _) in FILES.items():
        evidence = report["years"][str(year)]
        files = evidence["files"]
        if ([(r["flow"], r["id"]) for r in files] != [("export", export), ("import", imports)]
                or any(not re.fullmatch("[a-f0-9]{64}", r["sha256"]) for r in files)
                or evidence["tables"] != dict(zip(FLOWS, trade_tables(year), strict=True))):
            raise ValueError("Japan World source identity changed")
        for month, audit in sorted(evidence["months"].items()):
            tables = []
            for kind in ("panel", "detail"):
                file = folder / f"{kind}_JP_{month}.parquet"
                if digest(file) != report["files"][file.name]:
                    raise ValueError("Changed Japan candidate file")
                tables.append(pq.read_table(file).to_pylist())
            rows, controls = _month(month, *tables, audit,
                                    [r for r in additions if r["month"] == month],
                                    [r for r in remaining if r["month"] == month])
            groups.extend(rows)
            checks.extend(controls)
    return dict(candidate=report["candidate"], verification_sha256=fingerprint,
                declaration_digest=result["declaration_digest"], rows=len(additions),
                positive=25, zero=251, remaining=len(remaining), groups=groups, controls=checks,
                remaining_digest=result["remaining_digest"],
                remaining_yen_digest=change_digest([
                    (r["month"], r["flow"], r["native_code"], r["partner_native"], int(r["amount"]))
                    for r in remaining]))


def write_review(root):
    """Write private evidence beside the candidate, leaving the panel untouched."""
    result = review_expanded(root)
    output = Path(root) / "expanded-review.json"
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, sort_keys=True, allow_nan=False)
    controls = result["controls"]
    exact = sum(r["exact"] for r in controls)
    print(f"Japan expansion: {len(result['groups'])} added bilateral keys, "
          f"{len(controls)} World checks, {exact} exact and "
          f"{len(controls) - exact} explained by remaining exclusions")


if __name__ == "__main__":
    import sys

    candidate, = sys.argv[1:]
    write_review(candidate)
