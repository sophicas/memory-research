"""Rebuild only the reviewed JP memory extension in a disposable runner."""
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from scripts.watch_publications import build_default_registry, fetch
from memory_intel.ingestion.base import check_global_gate
from memory_intel.orchestration.history_panel import HistoryPanel
from memory_intel.orchestration.national import (
    JP_MEMORY, PARTNER_VERSION, active_national, historical_fx, normalize,
)

MONTHS = [f"{year}-{i:02}" for year in range(2007, 2017) for i in range(1, 13)]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_fx(raw, rates, months):
    """Independently verify the quote direction and one-to-one period alignment."""
    series, = json.loads(raw, parse_float=Decimal)["RESULTSET"]
    if series["SERIES_CODE"] != "FXERM07" or series["FREQUENCY"].upper() not in ("M", "MONTHLY"):
        raise ValueError("Wrong BoJ time series")
    data = series["VALUES"]
    quotes = {}
    for date, value in zip(data["SURVEY_DATES"], data["VALUES"], strict=True):
        period = str(date).replace("/", "").replace("M", "").replace("-", "")
        month = period[:4] + "-" + period[4:]
        quote = Decimal(str(value))
        if month in quotes or not quote.is_finite() or quote <= 0:
            raise ValueError("Invalid monthly quote")
        quotes[month] = quote
    if set(quotes) != set(months) or set(rates) != {(m, "JPY") for m in months}:
        raise ValueError("BoJ coverage mismatch")
    for month, quote in quotes.items():
        if abs(Decimal(str(rates[month, "JPY"])) * quote - 1) > Decimal("1e-14"):
            raise ValueError("BoJ reciprocal mismatch")
    return quotes


def build_month(month, rows, rates, quote):
    rate = rates[month, "JPY"]
    for row in rows:
        if (row["month"] != month or row["reporter"] != "JP" or row["currency"] != "JPY"
                or row["source_id"] != "trade_jp_estat"
                or row["native_code"] not in JP_MEMORY.get(row["flow"], {})
                or row["usd_per_jpy"] != rate or row["usd"] != row["amount"] * rate
                or not math.isfinite(row["usd"]) or row["amount"] < 0
                or abs(Decimal(str(row["usd"])) - Decimal(str(row["amount"])) / quote) > Decimal("0.005")):
            raise ValueError(f"Unverified conversion or declaration in {month}")
    panel, detail, rex, excluded = normalize(rows, rates)
    if rex or any(r["partner_native"] != "50622" or r["reason"] != "unmapped_or_aggregate"
                  for r in excluded) or any(r["partner_native"] == "50622" for r in detail):
        raise ValueError("Unexpected partner classification")
    if len(rows) != len(detail) + len(excluded) or {r["flow"] for r in panel} != {"import", "export"}:
        raise ValueError("Lost Japanese evidence")
    for row in panel:
        if abs(Decimal(str(row["usd"])) - Decimal(str(row["native_value"])) / quote) > Decimal("0.005"):
            raise ValueError("Panel conversion differs from native total")
    return panel, detail, excluded


def routes(files, expected):
    with HistoryPanel()._build(files) as db:
        where = "month BETWEEN '2007-01' AND '2016-12' AND hs6='854232' AND (r='JP' OR p='JP')"
        if db.execute("SELECT count(*) FROM keyed WHERE r='JP' AND " + where).fetchone()[0] != expected:
            raise ValueError("History panel lost declarations or overlaps prior JP data")
        result = {}
        for month, r, p, flow, usd, revision in db.execute(
                "SELECT month,r,p,flow,usd,revision FROM routes WHERE " + where).fetchall():
            key = (month, r, p) if flow == "export" else (month, p, r)
            if key in result:
                raise ValueError("Duplicate physical route")
            result[key] = (flow, usd, revision)
        return result


def compare_routes(old, new, panel):
    expected = old.copy()
    for row in panel:
        flow, partner = row["flow"], row["partner"]
        key = (row["month"], "JP", partner) if flow == "export" else (row["month"], partner, "JP")
        if key not in expected or flow == "export":
            expected[key] = (flow, row["usd"], row["revision"])
    if expected != new:
        raise ValueError("Unexplained route change")
    replaced = {k for k in old if old[k] != new[k]}
    return dict(before=len(old), after=len(new), added=len(new)-len(old),
                mirror_replacements=len(replaced),
                positive_to_zero=sum(old[k][1] > 0 and new[k][1] == 0 for k in replaced),
                revision_conflicts=sum(old[k][2] != new[k][2] for k in replaced))


def main():
    root = Path("jp-private/candidate")
    manifest = json.loads((root / "manifest.json").read_text())
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if any(registry.get_source_config(s).is_blocked for s in ("fx_boj", "trade_jp_estat")):
        raise PermissionError("Source disabled")
    responses = []
    with httpx.Client(timeout=120) as client:
        def get(*args):
            responses.append(fetch(client, *args))
            return responses[-1]
        rates = historical_fx(registry, get, MONTHS[0], MONTHS[-1], {"JPY"})
    raw, = responses
    quotes = verify_fx(raw, rates, MONTHS)
    fx_hash = hashlib.sha256(raw).hexdigest()
    data = Path("baseline")
    base = active_national(data)
    history = data / "history" / (data / "history/active.txt").read_text().strip()
    if base.name != "v20261231_075853" or not history.is_dir():
        raise ValueError("Wrong rehearsal baseline")
    files = sorted(str(p) for directory in (base, history) for p in directory.glob("panel_*.parquet"))
    before = routes(files, 0)
    out = Path("extension")
    out.mkdir()
    coverage, additions, counts = {}, [], Counter()
    for year in range(2007, 2017):
        path = root / f"jp_{year}.parquet"
        if digest(path) != manifest["years"][str(year)]["sha256"]:
            raise ValueError("Unexpected Japanese archive")
        by_month = defaultdict(list)
        for row in pq.read_table(path).to_pylist():
            by_month[row["month"]].append(row)
        if set(by_month) != {m for m in MONTHS if m.startswith(str(year))}:
            raise ValueError("Missing period")
        for month, rows in sorted(by_month.items()):
            panel, detail, grouped = build_month(month, rows, rates, quotes[month])
            additions.extend(panel)
            counts.update(panel=len(panel), detail=len(detail), grouped=len(grouped),
                          zeros=sum(r["amount"] == 0 for r in rows))
            for kind, records in (("panel", panel), ("detail", detail)):
                dest = out / f"{kind}_JP_{month}.parquet"
                pq.write_table(pa.Table.from_pylist(records), dest, compression="zstd")
                if pq.read_table(dest).to_pylist() != records:
                    raise ValueError("Shard round trip failed")
            coverage["JP_" + month.replace("-", "")] = dict(
                panel=len(panel), detail=len(detail), reexports=0, excluded=len(grouped),
                imports=sum(r["flow"] == "import" for r in panel), partner_version=PARTNER_VERSION,
                products=["854232"], commodity_audit="53126029494")
    if (counts["detail"], counts["grouped"], counts["zeros"]) != (33708, 60, 12429):
        raise ValueError("Unexpected historical scope")
    after = routes(files + sorted(map(str, out.glob("panel_*.parquet"))), len(additions))
    changes = compare_routes(before, after, additions)
    (out / "coverage.json").write_text(json.dumps(coverage, sort_keys=True))
    pq.write_table(pa.Table.from_pylist([dict(month=m, currency="JPY", usd_per_unit=rates[m, "JPY"])
                                         for m in MONTHS]), out / "rates.parquet")
    report = dict(base=base.name, history=history.name, counts=counts, changes=changes,
                  fx_months=len(quotes), fx_hash=fx_hash, same_response=[fx_hash] == manifest["fx_sha256"],
                  files={p.name: digest(p) for p in out.iterdir()})
    Path("rehearsal.json").write_text(json.dumps(report, sort_keys=True))
    print(counts, changes, "Same BoJ response", report["same_response"])
    if changes["revision_conflicts"]:
        raise ValueError("Unresolved revision conflicts")


if __name__ == "__main__":
    main()
