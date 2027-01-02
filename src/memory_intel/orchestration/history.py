"""Reproducible monthly Comext panel, outside the current snapshot."""
import csv
import hashlib
import io
import json
import math
import re
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from memory_intel.core.publication_dates import default_publication_month, is_valid_month
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.raw_writer import RawArtifactWriter
from memory_intel.ingestion.registry import build_default_registry

REPORTERS = "AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split()
SUBCODES = ["854232" + suffix for suffix in "11 19 31 39 45 55 61 69 75 90".split()]
PRODUCTS = ["854232", "852351", "847330"]
# Eurostat DS-045409 product labels. MCO and multichip codes do not identify DRAM.
CN8_RESIDUAL = "854232XX"
CN8_LABELS = {
    CN8_RESIDUAL: "Unallocated (XX)",
    "85423210": "Multichip ICs",  # Historical CN through 2016
    "85423211": "Multi-component ICs",
    "85423219": "Multichip ICs",
    "85423255": "UV EPROM",
    "85423275": "Non-flash EEPROM",
    "85423290": "Unspecified ICs",
    "85423231": "DRAM",
    "85423239": "DRAM",
    "85423245": "SRAM",
    "85423261": "Flash",
    "85423269": "Flash",
}
ECB = "https://data-api.ecb.europa.eu/service/data/EXR/M.USD.EUR.SP00.A"
COMEXT = "trade_eurostat_comext"


def parse_panel(cells, fx):
    by_key = {}
    for r in cells:
        if r["freq"] != "M" or r["flow"] not in ("1","2"):
            continue
        partner = r["partner"]
        if (not re.fullmatch("[A-Z]{2}",partner) or partner.startswith("Q") and partner!="QA"
                or partner in {"EU","XC","XL","XX"}):
            continue
        if r.get("status_flag") == ":" or r.get("value") is None:
            continue
        key = (r["time"],r["reporter"],partner,r["product"],r["flow"])
        value = float(r["value"])
        if not math.isfinite(value) or value < 0:
            raise ValueError("Invalid Comext amount")
        fields = by_key.setdefault(key,{})
        if r["indicators"] in fields:
            raise ValueError("Duplicate Comext observation")
        fields[r["indicators"]] = value
    for (month, reporter, partner, product, flow), fields in by_key.items():
        if "VALUE_IN_EUROS" not in fields:
            continue
        rate = fx[month]
        if not math.isfinite(rate) or rate <= 0:
            raise ValueError("Invalid ECB rate")
        yield dict(month=month, reporter=reporter, partner=partner, hs6=product,
                   flow="import" if flow=="1" else "export", revision=("HS2007" if month < "2012" else
                   "HS2012" if month < "2017" else "HS2017" if month < "2022" else "HS2022"),
                   source_id=COMEXT, valuation="CIF" if flow=="1" else "FOB",
                   qty=fields.get("SUPPLEMENTARY_QUANTITY"), qty_unit=None,
                   kg_estimated=False, re_export_flag="unspecified",
                   euros=fields["VALUE_IN_EUROS"], usd=fields["VALUE_IN_EUROS"]*rate,
                   kg=100*fields["QUANTITY_IN_100KG"] if fields.get("QUANTITY_IN_100KG") else None,
                   supplementary=fields.get("SUPPLEMENTARY_QUANTITY"))


def separate_historical_groups(rows, output, key, manifest):
    """Keep former customs territories outside current ISO corridors.

    EU 1833/2006 lists AN as the Netherlands Antilles. EU 1106/2012 replaces
    this classification from January 2013. Never split AN across successors.
    """
    grouped = [r for r in rows if r["partner"] == "AN"]
    if not grouped:
        return rows
    if any(r["month"] >= "2013-01" or r["source_id"] != COMEXT for r in grouped):
        raise ValueError("Review unexpected AN declaration outside the Comext classification period")
    bucket = output / "historical_groups"
    bucket.mkdir(exist_ok=True)
    path = bucket / f"AN_{key}.parquet"
    pq.write_table(pa.Table.from_pylist(grouped), path, compression="zstd")
    manifest["historical_groups"].append(dict(
        code="AN", label="Netherlands Antilles", classification="EU 1833/2006",
        path=path.relative_to(output).as_posix(), sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        rows=len(grouped), first=min(r["month"] for r in grouped), last=max(r["month"] for r in grouped)))
    return [r for r in rows if r["partner"] != "AN"]


def build_history(root: Path, *, allow_live=False, end=None, detail=False, resume=None, start_year=None,
                  include_proxies=False, include_xx=True):
    """Download a bounded monthly panel. CN8 is separate and never added to HS6."""
    if not allow_live:
        raise ValueError("Explicit --allow-live required for the Comext and ECB panel")
    if detail and include_proxies:
        raise ValueError("Proxy HS6 products cannot be mixed with CN8 detail")
    stamp = datetime.now(UTC)
    if end is None or (isinstance(end, str) and not end.strip()):
        end = default_publication_month(COMEXT, now=stamp)
    if not is_valid_month(end) or not (("2022-01" if detail else "2010-01") <= end < stamp.strftime("%Y-%m")):
        raise ValueError("Invalid end month for this history series")
    vintage = resume or stamp.strftime("v%Y%m%d_%H%M%S") + ("_cn" if detail else "")
    if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}(_cn)?",vintage):
        raise ValueError("Invalid vintage")
    writer = RawArtifactWriter(root/"raw")
    output = root/("cn8" if detail else "history")/vintage
    output.mkdir(parents=True, exist_ok=bool(resume))
    if (output/"manifest.json").exists():
        raise ValueError("Cannot overwrite a finished vintage")
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    adapter = registry.create_adapter(COMEXT)
    if adapter.config.is_blocked or registry.get_source_config("fx_ecb").is_blocked:
        raise ValueError("Blocked panel source")
    batches = [("panel_", SUBCODES, 1)] if detail else [("panel_", PRODUCTS, 4)]
    if include_proxies:
        from memory_intel.orchestration.asia import PROXIES
        batches.append(("panel_proxy_", list(PROXIES), 3))
    start = 2022 if detail else (registry.app_config["history"]["target_start_year"]
                                if start_year is None else start_year)
    if not 2010 <= start <= int(end[:4]):
        raise ValueError("Invalid history start year")
    months = [f"{y}-{m:02d}" for y in range(start,int(end[:4])+1)
              for m in range(1,13) if f"{y}-{m:02d}" <= end]
    manifest = dict(vintage=vintage, data_label="REAL_PARTIAL", is_synthetic=False, sources=[], rows=0, historical_groups=[], parsed_rows=0,
                    reporters=REPORTERS, products=[hs for _, codes, _ in batches for hs in codes], start=months[0], end=end, files={}, missing=[])
    if detail and include_xx:
        manifest["products"].append(CN8_RESIDUAL)
    print("vintage",vintage,flush=True)
    with httpx.Client(timeout=70, headers={"Connection": "close"}, http2=False, trust_env=False) as client:
        def fetch(source, key, url, params, ext="json"):
            path = root/"raw"/source/vintage/(key+"."+ext)
            if resume and path.exists():
                content = path.read_bytes()
                meta = json.loads(Path(str(path)+".meta.json").read_text(encoding="utf8"))
                if (meta["url"]!=url or meta["params"]!=params or meta["http_status"]!=200 or
                        meta["is_synthetic"] or hashlib.sha256(content).hexdigest()!=meta["sha256"]):
                    raise ValueError(f"Cache verification failed for {key}")
            else:
                for attempt in range(4):
                    time.sleep(1+attempt*6)
                    try:
                        response = client.get(url, params=params)
                        if response.status_code == 200:
                            break
                        if response.status_code == 429:
                            time.sleep(min(300, int(response.headers.get("Retry-After", "60"))))
                        response.raise_for_status()
                    except httpx.HTTPError:
                        if attempt == 3:
                            raise
                if response.status_code != 200:
                    raise ValueError("Expected HTTP 200")
                content = response.content
                ref = writer.write(source_id=source, vintage=vintage, artifact_id=key, ext=ext, payload=content,
                             url=url, params=params, http_status=200, content_type=response.headers.get("content-type"),
                             retrieved_at=datetime.now(UTC).isoformat())
                meta = ref.metadata.to_dict()
            manifest["sources"].append(dict(key=key, url=str(httpx.URL(url,params=params)),
                retrieved=meta["retrieved_at"], http_status=200, sha256=meta["sha256"]))
            return content

        raw = fetch("fx_ecb","eurusd",ECB,dict(startPeriod=months[0],endPeriod=end,format="csvdata"),"csv")
        fx = {}
        for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
            if r["TIME_PERIOD"] in fx:
                raise ValueError("Duplicate monthly ECB rate")
            fx[r["TIME_PERIOD"]] = float(r["OBS_VALUE"])
        if set(months)-set(fx):
            raise ValueError("Missing monthly ECB rate")
        indicators = ["VALUE_IN_EUROS","QUANTITY_IN_100KG"]
        if detail:
            indicators.append("SUPPLEMENTARY_QUANTITY")
        windows = ((prefix, codes, months[offset:offset+size])
                   for prefix, codes, size in batches for offset in range(0, len(months), size))
        for prefix, products, window in windows:
            key = prefix + window[0]
            raw = fetch(COMEXT, key, adapter.base_url, dict(product=products, reporter=REPORTERS, freq="M",
                time=window, indicators=indicators, lang="en"))
            body = json.loads(raw)
            manifest["sources"][-1]["updated"] = body.get("updated")
            manifest["sources"][-1]["products"] = body["dimension"]["product"]["category"].get("label",{})
            rows = list(parse_panel(adapter.parse(raw),fx))
            if detail and include_xx:
                # A separate query avoids the Comext size limit for large cubes.
                extra = fetch(COMEXT, "xx_" + window[0], adapter.base_url,
                              dict(product=CN8_RESIDUAL, reporter=REPORTERS, freq="M",
                                   time=window, indicators=["VALUE_IN_EUROS"], lang="en"))
                payload = json.loads(extra)
                source = manifest["sources"][-1]
                source["updated"] = payload.get("updated")
                source["products"] = payload["dimension"]["product"]["category"].get("label", {})
                if not source["products"].get(CN8_RESIDUAL):
                    raise ValueError("Missing Eurostat XX metadata")
                additions = list(parse_panel(adapter.parse(extra), fx))
                if any(r["hs6"] != CN8_RESIDUAL or r["month"] not in window or r["reporter"] not in REPORTERS
                       for r in additions):
                    raise ValueError("Unexpected residual product")
                rows.extend(additions)
            manifest["parsed_rows"] += len(rows)
            rows = separate_historical_groups(rows, output, key, manifest)
            expected = {(m,r,h) for m in window for r in REPORTERS for h in products}
            found = {(x["month"],x["reporter"],x["hs6"]) for x in rows}
            if detail and include_xx:
                found = {t for t in found if t[2] != CN8_RESIDUAL}
            if found-expected or {x[0] for x in found} != set(window) or {x[1] for x in found} != set(REPORTERS):
                raise ValueError(f"Invalid coverage for {window}")
            if include_proxies and {(m, h) for m, _, h in found} != {(m, h) for m in window for h in products}:
                raise ValueError(f"Entire Comext product month missing for {key}")
            manifest["missing"].extend(sorted(expected-found))
            out = output/f"{key}.parquet"
            table = pa.Table.from_pylist(rows)
            if detail:
                table = table.rename_columns(["cn8" if k=="hs6" else k for k in table.column_names])
            else:
                table = table.drop(["supplementary"])
            pq.write_table(table,out,compression="zstd")
            manifest["files"][out.name] = hashlib.sha256(out.read_bytes()).hexdigest()
            manifest["rows"] += len(rows)
            print(window[0],len(rows),flush=True)
    if manifest["rows"] + sum(g["rows"] for g in manifest["historical_groups"]) != manifest["parsed_rows"]:
        raise ValueError("Unaccounted Comext declarations")
    (output/"manifest.json").write_text(json.dumps(manifest),encoding="utf8")
    pointer = output.parent/"active.txt"
    (output/"ready").write_text(vintage, encoding="ascii")
    (output/"ready").replace(pointer)
    return vintage


def query_history(root, reporter, hs6, flow, partner=""):
    import re

    import duckdb

    pointer = root / "history" / "active.txt"
    if not pointer.exists():
        return {"series": [], "partners": []}
    vintage = pointer.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", vintage):
        raise ValueError("Invalid history pointer")
    folder = pointer.parent / vintage
    meta = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        db.execute("SET threads=2")
        db.read_parquet(str(folder / "*.parquet"), union_by_name=True).create_view("panel")
        # Legacy shards predate the weight flag. Keep declarations in trade totals
        # while matching the same eligible observations on both sides of USD/kg.
        db.execute("""CREATE TEMP TABLE scoped AS
            SELECT month, revision, reporter, partner, usd,
                CASE WHEN NOT coalesce(kg_estimated, false) AND kg>0 AND isfinite(kg)
                          AND usd>=0 AND isfinite(usd) THEN kg END AS kg
            FROM (SELECT * FROM panel UNION ALL BY NAME SELECT NULL::BOOLEAN kg_estimated WHERE false)
            WHERE reporter=? AND hs6=? AND flow=?""", [reporter,hs6,flow])
        series = db.execute("""
            WITH groups AS (
                SELECT month, revision, sum(usd) AS total,
                    sum(usd) FILTER (WHERE ?='' OR partner=?) AS value_usd,
                    sum(usd) FILTER (WHERE kg>0 AND (?='' OR partner=?)) /
                        nullif(sum(kg) FILTER (WHERE kg>0 AND (?='' OR partner=?)),0) AS unit_value
                FROM scoped GROUP BY month,revision)
            SELECT month,revision,round(value_usd,2),round(value_usd*100/nullif(total,0),2),
                   round(unit_value,2) FROM groups ORDER BY month
        """, [partner]*6).fetchall()
        latest = series[-1][0] if series else ""
        previous = str(int(latest[:4])-1)+latest[4:] if latest else ""
        partners = db.execute("""
            SELECT partner, round(sum(usd) FILTER(WHERE month=?),2),
                round(sum(usd) FILTER(WHERE month=?),2)
            FROM scoped GROUP BY partner ORDER BY 2 DESC NULLS LAST, partner
        """, [latest,previous]).fetchall()
        scope_row = db.execute("SELECT count(DISTINCT reporter), min(month), max(month) FROM scoped").fetchone()
    return dict(**meta, scope={"reporter_count": scope_row[0], "first_month": scope_row[1], "last_month": scope_row[2], "source_count": len(meta.get("sources", []))}, series=series, partners=partners)


def query_cn8_breakdown(root: Path, *, date_from="", date_to="", vintage=None):
    return query_cn8_report(root, date_from=date_from, date_to=date_to, vintage=vintage)[0]


def query_cn8_report(root: Path, *, date_from="", date_to="", vintage=None, parent_files=()):
    """Read the optional CN8 panel without adding it to the HS6 totals."""
    import duckdb

    pointer = root / "cn8" / "active.txt"
    if vintage is None:
        vintage = pointer.read_text(encoding="ascii").strip() if pointer.is_file() else ""
    if not vintage:
        return [], {}
    if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}_cn", vintage):
        raise ValueError("Invalid CN8 active pointer")
    folder = pointer.parent / vintage
    files = sorted(
        str(path) for path in folder.glob("panel_????-??.parquet")
        if (date_from or "0000-01") <= path.stem[6:] <= (date_to or "9999-12")
    )
    if not files:
        return [], {}
    clauses = ["usd IS NOT NULL"]
    params: list[str | list[str]] = [files]
    if date_from:
        clauses.append("month >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("month <= ?")
        params.append(date_to)
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        rows = db.execute(
            f"""SELECT cn8, SUM(usd) AS usd, MIN(month), MAX(month),
                   SUM(usd) FILTER (WHERE flow='import'),
                   SUM(usd) FILTER (WHERE flow='export') FROM read_parquet(?) WHERE {' AND '.join(clauses)} GROUP BY cn8""",
            params,
        ).fetchall()
        checks = {}
        if parent_files and rows:
            # Compare Comext with Comext before any route selection or mirror fills.
            # Match by month and flow so unavailable months cannot create a false gap.
            audit = db.execute(f"""
                WITH detail AS (
                    SELECT month, flow, reporter, partner, sum(usd) AS child
                    FROM read_parquet(?) WHERE {' AND '.join(clauses)} GROUP BY ALL
                ), parent AS (
                    SELECT month, flow, reporter, partner, sum(usd) AS base
                    FROM read_parquet(?) WHERE hs6='854232' AND usd IS NOT NULL
                      AND NOT (partner='AN' AND month<'2013-01')
                    GROUP BY ALL
                ), shared AS (
                    SELECT month, flow FROM detail INTERSECT SELECT month, flow FROM parent
                )
                SELECT flow, count(DISTINCT month), sum(base), sum(child),
                       sum(greatest(coalesce(base,0)-coalesce(child,0),0)),
                       sum(greatest(coalesce(child,0)-coalesce(base,0),0))
                FROM parent FULL JOIN detail USING (month,flow,reporter,partner)
                JOIN shared USING (month,flow) GROUP BY flow
            """, [*params, list(parent_files)]).fetchall()
            for flow, months, base, child, short, excess in audit:
                checks[flow + "s"] = {
                    "months": months, "parent": round(base, 2), "detail": round(child, 2),
                    "shortfall": round(short, 2), "excess": round(excess, 2),
                }
    grouped: dict[str, tuple[list[str], float]] = {}
    sides: dict[str, list[float]] = {}
    capacity = {}
    for code, value, _, _, imports, exports in rows:
        code = str(code)
        label = CN8_LABELS.get(code, "Other memory")
        codes, amount = grouped.get(label, ([], 0.0))
        amounts = sides.setdefault(label, [0., 0.])
        amounts[0] += float(imports or 0)
        amounts[1] += float(exports or 0)
        if code in {"85423231", "85423239", "85423261", "85423269"}:
            capacity.setdefault(label, []).append({
                "code": code, "above_512_mbit": code.endswith("9"),
                "imports": round(float(imports or 0), 2), "exports": round(float(exports or 0), 2),
            })
        codes.append(code)
        grouped[label] = (codes, amount + float(value or 0))
    if not rows:
        return [], {}
    first = min(row[2] for row in rows)
    last = max(row[3] for row in rows)
    total = sum(amount for _, amount in grouped.values())
    return [
        {"cn8": ",".join(sorted(codes)), "label": label, "start": first, "end": last,
         "capacity": sorted(capacity.get(label, []), key=lambda row: row["code"]),
         "total_usd": round(amount, 2),
         "imports": round(sides[label][0], 2), "exports": round(sides[label][1], 2),
         "share_pct": round(amount * 100 / total, 1) if total else 0.0}
        for label, (codes, amount) in sorted(grouped.items(), key=lambda item: item[1][1], reverse=True)
    ], checks
