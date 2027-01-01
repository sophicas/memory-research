"""Private pre-2017 Japanese HS 854232 observations. No activation or subtype inference."""
from collections import Counter
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from scripts.action_data import bootstrap
from scripts.watch_publications import fetch, build_default_registry
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.japan_trade import trade_tables
from memory_intel.orchestration.jp_trade import japan_months
from memory_intel.orchestration.national import historical_fx, resolve_partner


def summarize(rows, periods, rates):
    counts, unknown, keys = Counter(), Counter(), set()
    for row in rows:
        month, flow = row["month"], row["flow"]
        key = month, flow, row["partner_native"], row["native_code"]
        if (key in keys or month not in periods or flow not in {"import", "export"}
                or row["currency"] != "JPY" or row["amount"] < 0
                or not row["native_code"].startswith("854232") or len(row["native_code"]) != 9):
            raise ValueError("Unexpected Japanese memory declaration")
        keys.add(key)
        partner = resolve_partner(row)
        if not partner or partner == "JP":
            unknown[row["partner_native"], row["partner_name"]] += 1
            partner = None
        rate = rates[month, "JPY"]
        row.update(partner=partner, usd_per_jpy=rate, usd=row["amount"] * rate,
                   revision="HS2007" if month < "2012" else "HS2012",
                   table=trade_tables(int(month[:4]))[flow == "import"])
        counts[month, flow] += 1
    if set(counts) != {(m, f) for m in periods for f in ("import", "export")}:
        raise ValueError("Missing Japanese month or direction")
    return dict(rows=len(keys), zero=sum(r["amount"] == 0 for r in rows),
                unresolved=[dict(code=k, name=v, rows=n) for (k,v),n in sorted(unknown.items())],
                by_period={m: {f: counts[m, f] for f in ("import", "export")} for m in periods})


def collect(root, registry, client):
    root.mkdir()
    periods = [f"{y}-{m:02d}" for y in range(2007, 2017) for m in range(1, 13)]
    bootstrap(root, periods)
    adapter = registry.create_adapter("trade_jp_estat")
    hashes = []
    def get(*args):
        raw = fetch(client, *args)
        hashes.append(hashlib.sha256(raw).hexdigest())
        return raw

    rates = historical_fx(registry, get, periods[0], periods[-1], {"JPY"})
    if any((m, "JPY") not in rates for m in periods):
        raise ValueError("Missing same-month BoJ rate")
    report = dict(status="research_only", retrieved=datetime.now(UTC).isoformat(),
                  fx_sha256=list(hashes), years={}, metadata={
                      p.stem:hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in (root / "estat_metadata").glob("*.json")})
    out = root / "candidate"
    out.mkdir()
    for year in range(2007, 2017):
        hashes.clear()
        months = [m for m in periods if m.startswith(str(year))]
        rows = list(japan_months(root, adapter, get, months, "854232"))
        info = summarize(rows, months, rates)
        path = out / f"jp_{year}.parquet"
        pq.write_table(pa.Table.from_pylist(rows), path, compression="zstd")
        if pq.read_table(path).to_pylist() != rows:
            raise ValueError("Evidence round trip mismatch")
        report["years"][year] = dict(**info, response_hashes=list(hashes),
                                     sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        print(year, len(rows), "unresolved", sum(x["rows"] for x in info["unresolved"]), flush=True)
    (out / "manifest.json").write_text(json.dumps(report), encoding="utf8")


if __name__ == "__main__":
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if any(registry.get_source_config(s).is_blocked for s in ("trade_jp_estat", "fx_boj")):
        raise PermissionError("Source disabled")
    with httpx.Client(timeout=120) as client:
        try:
            collect(Path("jp-private"), registry, client)
        except httpx.HTTPError as exc:
            raise RuntimeError("Historical request failed: " + type(exc).__name__) from None
