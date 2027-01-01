"""Replay every native Japanese memory declaration against the full measure set."""
from collections import Counter
from functools import partial
import hashlib
import json
from pathlib import Path
import unicodedata

import httpx
import pyarrow.parquet as pq

from scripts.action_data import bootstrap
from scripts.japan_fields import native_fields
from scripts.watch_publications import fetch, build_default_registry
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.japan_trade import trade_tables
from memory_intel.orchestration.national import resolve_partner


def audit(rows, names, cells, periods, codes):
    archived, assigned, excluded = {}, {}, Counter()
    for r in rows:
        partner = r["partner_native"]
        key = partner, r["month"], r["native_code"]
        if key in archived or names.get(partner) != unicodedata.normalize("NFKC", r["partner_name"]).strip():
            raise ValueError("Duplicate or renamed Japanese declaration")
        archived[key] = r["amount"]
        iso = resolve_partner(r)
        if not iso or iso == "JP":
            excluded[partner] += 1
        elif assigned.setdefault(iso, partner) != partner:
            raise ValueError("Two native partners mapped to one economy")
    counts = Counter()
    observed = {}
    for partner, values in cells.items():
        for code in codes:
            amounts = []
            for month in periods:
                field = values.get((month, code))
                if field is None:
                    continue
                if field["yen"] is None:
                    counts["markers"] += 1
                    continue
                if field.get("annotations"):
                    counts["annotated"] += 1
                observed[partner, month, code] = field["yen"]
                amounts.append(field["yen"])
            annual = values.get(("annual", code), {}).get("yen")
            if not amounts and annual is None:
                counts["no_numeric_fields"] += 1
            elif annual is None or len(amounts) != 12:
                counts["incomplete"] += 1
            else:
                counts["exact" if sum(amounts) == annual else "conflict"] += 1
    counts["compared"] = len(observed)
    counts["differences"] = sum(observed.get(k) != archived.get(k) for k in observed.keys() | archived.keys())
    counts["mapped"] = len(archived) - sum(excluded.values())
    return dict(counts=dict(counts), excluded=dict(excluded))


def review(registry, root, client):
    manifest = json.loads((root / "candidate/manifest.json").read_text())
    if manifest["status"] != "research_only":
        raise ValueError("Wrong archive")
    bootstrap(root, [f"{y}-01" for y in range(2007, 2017)])
    adapter = registry.create_adapter("trade_jp_estat")
    report, totals, exclusions = {}, Counter(), Counter()
    for year in range(2007, 2017):
        path = root / "candidate" / f"jp_{year}.parquet"
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest["years"][str(year)]["sha256"]:
            raise ValueError("Invalid annual archive digest")
        rows = pq.read_table(path).to_pylist()
        for flow, table in zip(("export", "import"), trade_tables(year)):
            meta = json.loads((root / "estat_metadata" / f"{table}.json").read_text())
            source, names, cells, periods, codes = native_fields(
                meta, adapter, partial(fetch, client), year, flow=flow)
            result = audit([r for r in rows if r["flow"] == flow], names, cells, periods, codes)
            totals.update(result["counts"])
            exclusions.update(result["excluded"])
            report[f"{year}-{flow}"] = dict(**result, table=table, sha256=source["sha256"])
    print("Annual checks", dict(totals), "excluded", dict(exclusions))
    Path("annual.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    if (totals["compared"] != 33768 or totals["differences"] or totals["conflict"]
            or totals["incomplete"] or not totals["exact"] or exclusions != {"50622": 60}):
        raise ValueError("Japanese annual review requires investigation")


if __name__ == "__main__":
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if registry.get_source_config("trade_jp_estat").is_blocked:
        raise PermissionError("Source disabled")
    with httpx.Client(timeout=120) as client:
        try:
            review(registry, Path("jp-private"), client)
        except httpx.HTTPError as exc:
            raise RuntimeError("Japan source unavailable: " + type(exc).__name__) from None
