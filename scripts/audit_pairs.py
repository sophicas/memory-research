"""Inventory every directed pair and HS6 over all loaded months. No HTTP requests."""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from memory_intel.orchestration.asia import PRODUCTS, PROXIES
from memory_intel.orchestration.history_panel import HistoryPanel
from memory_intel.orchestration.national import active_national
from memory_intel.orchestration.pair_audit import reconciliation, review_context


def inventory(con, output, economies, products):
    """Store monthly evidence sparsely and a complete pair/product index.

    Every absent month within the calendar has unknown trade, never inferred zero.
    The reporter calendar is separate so partner gaps can be investigated.
    """
    con.execute("CREATE TEMP TABLE economies AS SELECT unnest(?) AS code", [sorted(set(economies))])
    con.execute("CREATE TEMP TABLE products AS SELECT unnest(?) AS hs6", [sorted(set(products))])
    unmapped = con.execute("""
        SELECT code, count(*) FROM (
            SELECT r AS code FROM keyed UNION ALL SELECT p FROM keyed
        ) WHERE code NOT IN (SELECT code FROM economies) GROUP BY code ORDER BY code
    """).fetchall()
    start, end, n = con.execute("""
        SELECT min(month), max(month), count(*) FROM keyed JOIN products USING(hs6)
    """).fetchone()
    if not n:
        raise ValueError("No declarations in the selected products")
    calendar_months = con.execute("""
        SELECT date_diff('month',strptime(?,'%Y-%m'),strptime(?,'%Y-%m'))+1
    """, [start, end]).fetchone()[0]
    output.mkdir(parents=True, exist_ok=True)
    con.execute("""
        CREATE TEMP VIEW directed_evidence AS
        SELECT IF(flow='export',r,p) AS origin, IF(flow='export',p,r) AS destination,
               month, hs6, flow, source_id, revision, valuation, usd
        FROM keyed JOIN products USING(hs6)
        WHERE r IN (SELECT code FROM economies) AND p IN (SELECT code FROM economies)
    """)
    con.execute("""
        COPY (
          SELECT origin, destination, hs6, month,
                 max(usd) FILTER(flow='export') AS exporter_usd,
                 max(usd) FILTER(flow='import') AS importer_usd,
                 max(revision) FILTER(flow='export') AS export_revision,
                 max(revision) FILTER(flow='import') AS import_revision,
                 max(source_id) FILTER(flow='export') AS export_source,
                 max(source_id) FILTER(flow='import') AS import_source,
                 max(valuation) FILTER(flow='export') AS export_valuation,
                 max(valuation) FILTER(flow='import') AS import_valuation
          FROM directed_evidence GROUP BY ALL
        ) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)
    """, [str(output / "observations.parquet")])
    con.execute("""
        COPY (
          SELECT DISTINCT r AS reporter, month, hs6, flow, revision, source_id
          FROM keyed JOIN products USING(hs6)
        ) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)
    """, [str(output / "reporter_calendar.parquet")])
    con.execute("""
        COPY (
          WITH activity AS (
            SELECT reporter, hs6,
                   count(DISTINCT month) FILTER(flow='export') AS active_exports,
                   count(DISTINCT month) FILTER(flow='import') AS active_imports
            FROM read_parquet($3) GROUP BY reporter, hs6
          ), counts AS (
            SELECT origin, destination, hs6, min(month) AS first_seen, max(month) AS last_seen,
                   count(*) AS seen, count(exporter_usd) AS direct,
                   count(importer_usd) AS mirrors,
                   count(*) FILTER(exporter_usd IS NULL) AS mirror_only,
                   count(*) FILTER(exporter_usd=0) AS direct_zeros,
                   count(*) FILTER(importer_usd=0) AS import_zeros,
                   count(*) FILTER(nullif(export_revision,'')=import_revision) AS same_revision,
                   count(*) FILTER(nullif(export_revision,'')<>nullif(import_revision,'')) AS incompatible
            FROM read_parquet($1) GROUP BY ALL
          )
          SELECT a.code AS origin, b.code AS destination, t.hs6, first_seen, last_seen,
                 coalesce(seen,0) AS observed_months, coalesce(direct,0) AS export_months,
                 coalesce(mirrors,0) AS import_months, coalesce(mirror_only,0) AS mirror_only,
                 coalesce(direct_zeros,0) AS reported_export_zeros,
                 coalesce(import_zeros,0) AS reported_import_zeros,
                 coalesce(e.active_exports,0)-export_months AS export_partner_absent,
                 coalesce(i.active_imports,0)-import_months AS import_partner_absent,
                 $4-coalesce(e.active_exports,0) AS exporter_absent,
                 $4-coalesce(i.active_imports,0) AS importer_absent,
                 coalesce(same_revision,0) AS matched, coalesce(incompatible,0) AS incompatible
          FROM economies a CROSS JOIN economies b CROSS JOIN products t
          LEFT JOIN counts c ON a.code=c.origin AND b.code=c.destination AND t.hs6=c.hs6
          LEFT JOIN activity e ON e.reporter=a.code AND e.hs6=t.hs6
          LEFT JOIN activity i ON i.reporter=b.code AND i.hs6=t.hs6
          WHERE a.code<>b.code
        ) TO $2 (FORMAT PARQUET, COMPRESSION ZSTD)
    """, [str(output / "observations.parquet"), str(output / "bilateral_coverage.parquet"),
          str(output / "reporter_calendar.parquet"), calendar_months])
    count, seen, declarations, matched, mirrors, partner_absent, reporter_absent = con.execute("""
        SELECT count(*), count(*) FILTER(observed_months>0), sum(export_months+import_months),
               sum(matched), sum(mirror_only), sum(export_partner_absent+import_partner_absent),
                sum(exporter_absent+importer_absent) FROM read_parquet(?)
    """, [str(output / "bilateral_coverage.parquet")]).fetchone()
    size = len(set(economies))
    if count != size * (size - 1) * len(set(products)) or (not unmapped and declarations != n):
        raise ValueError("Inconsistent coverage totals")
    status = reconciliation(con, output, start, end, size)
    if (status["reported"] != declarations or status["partner_absent"] != partner_absent
            or status["reporter_absent"] != reporter_absent):
        raise ValueError("Declaration calendar differs from pair inventory")
    return dict(first=start, last=end, economies=size, directed_pair_products=count, **status,
                with_observations=seen, no_observations=count-seen, mapped_declarations=declarations,
                same_revision_matches=matched, mirror_only_months=mirrors, unmapped=dict(unmapped))


def audit(root):
    files = []
    vintages = {}
    for name in ("history", "national"):
        pointer = root / name / "active.txt"
        if not pointer.is_file():
            continue
        version = pointer.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", version):
            raise ValueError("Invalid active vintage")
        folder = active_national(root) if name == "national" else pointer.parent / version
        paths = sorted(folder.glob("panel_*.parquet"))
        if not paths:
            raise ValueError("Missing active shards")
        vintages[name] = version
        files.extend(map(str, paths))
    if not files:
        raise ValueError("No active panels")
    iso = json.loads((ROOT / "config/geography/iso3166.json").read_text(encoding="utf8"))
    base = root / "audit"
    base.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp, HistoryPanel().cursor(files, "declarations") as con:
        output = Path(tmp)
        summary = inventory(con, output, iso, PRODUCTS + PROXIES)
        cn8 = root / "cn8" / "active.txt"
        detail = []
        if "history" in vintages and cn8.is_file():
            version = cn8.read_text(encoding="ascii").strip()
            if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}_cn", version):
                raise ValueError("Invalid CN8 vintage")
            detail = sorted(str(p) for p in (cn8.parent / version).glob("panel_????-??.parquet"))
            if not detail:
                raise ValueError("Missing active CN8 shards")
            summary["cn8_vintage"] = version
        review_context(con, output, active_national(root), detail)
        summary["vintages"] = vintages
        (output / "coverage.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
        for path in sorted(output.iterdir(), key=lambda p: p.suffix == ".json"):
            path.replace(base / path.name)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data"))
    report = audit(parser.parse_args().root)
    print(json.dumps(report))
    if report["unmapped"]:
        raise SystemExit("Review unmapped country codes")
