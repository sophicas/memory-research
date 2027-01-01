"""Shares of the reporting country's own bilateral declarations, never mirror sums."""
from collections import defaultdict


def summarize_routes(corridors, periods):
    totals = defaultdict(float)
    for (reporter, _, flow), row in corridors.items():
        totals[reporter, flow, "all"] += row["value_usd"]
        for month, amount in row.get("monthly", {}).items():
            totals[reporter, flow, month] += amount
    result = {}
    for key, row in corridors.items():
        reporter, _, flow = key
        total = totals[reporter, flow, "all"]
        series = []
        for period in periods:
            value = row.get("monthly", {}).get(period)
            denom = totals[reporter, flow, period]
            series.append(dict(period=period, usd=round(value,2) if value is not None else None,
                               share=round(100*value/denom,2) if denom and value is not None else None))
        result[key] = dict(share=round(100*row["value_usd"]/total,2) if total else None,
                           monthly=series, products={k:round(v,2) for k,v in row.get("products",{}).items()})
    return result


def rank_routes(con, where_sql, params, *, all_pairs=False):
    """Rank normalized, mirror-resolved rows. SQL predicates are internal only."""
    selection = "" if all_pairs else "WHERE top_outgoing OR top_incoming"
    result = con.execute(f"""
    WITH directed AS (
        SELECT IF(flow='export',r,p) AS origin,
               IF(flow='export',p,r) AS destination, month, usd, flow
        FROM routes WHERE {where_sql}
    ), pairs AS (
        SELECT origin, destination, ROUND(SUM(usd),2) AS amount,
               COUNT(DISTINCT month) AS period_count,
               ROUND(SUM(IF(flow='export', usd, 0)),2) AS exporter_usd,
               ROUND(SUM(IF(flow='import', usd, 0)),2) AS mirror_usd,
               MIN(month) AS first_month, MAX(month) AS last_month
        FROM directed GROUP BY origin, destination HAVING SUM(usd)>0
    ), ranked AS (
        SELECT *,
               ROW_NUMBER() OVER (PARTITION BY origin ORDER BY amount DESC, destination)=1 AS top_outgoing,
               ROW_NUMBER() OVER (PARTITION BY destination ORDER BY amount DESC, origin)=1 AS top_incoming,
               ROUND(100*amount/SUM(amount) OVER (PARTITION BY origin),2) AS export_share,
               ROUND(100*amount/SUM(amount) OVER (PARTITION BY destination),2) AS import_share
        FROM pairs
    )
    SELECT * EXCLUDE (amount), amount AS value_usd FROM ranked {selection}
    ORDER BY amount DESC, origin, destination
    """, params)
    fields = [column[0] for column in result.description]
    return [dict(zip(fields, row)) for row in result.fetchall()]


def snapshot_leaders(rows, *, all_pairs=False):
    """Use the same directional ranking for the small offline snapshot."""
    if not rows:
        return []
    import duckdb
    import pyarrow as pa

    with duckdb.connect(config={"threads": 2}) as con:
        con.register("raw_flows", pa.Table.from_pylist(rows))
        con.execute("""
            CREATE TEMP VIEW routes AS
            SELECT * FROM raw_flows WHERE flow='export'
            UNION ALL
            SELECT i.* FROM raw_flows i
            ANTI JOIN raw_flows e ON e.flow='export' AND e.month=i.month
                AND e.hs6=i.hs6 AND e.r=i.p AND e.p=i.r
            WHERE i.flow='import'
        """)
        return rank_routes(con, "TRUE", [], all_pairs=all_pairs)

def globe_payload(routes):
    """Send the leaders plus compact rows for immediate country drill-down."""
    leaders, links = [], []
    for route in routes:
        if route["top_outgoing"] or route["top_incoming"]:
            leaders.append(route)
        else:
            links.append([route[k] for k in (
                "origin", "destination", "value_usd", "period_count", "first_month",
                "last_month", "exporter_usd", "mirror_usd", "export_share", "import_share"
            )])
    return {"leading_routes": leaders, "partner_routes": links}


def corridor_coverage(con, product_sql, params, a, b, origin, destination):
    """Observed history only. A missing partner row is not evidence of zero trade."""
    spans = con.execute(f"""
        SELECT r, flow, hs6, source_id, revision,
               min(month), max(month), count(DISTINCT month),
               min(month) FILTER (p IN ?), max(month) FILTER (p IN ?),
               count(DISTINCT month) FILTER (p IN ?)
        FROM keyed WHERE {product_sql} AND r IN ?
        GROUP BY ALL ORDER BY r, flow, hs6, source_id, revision
    """, [a + b, a + b, a + b, *params, a + b]).fetchall()
    return [
        dict(reporter=origin if r in a else destination, flow=flow, hs6=code,
             source_id=source, revision=revision, reporter_first=start, reporter_last=end,
             reporter_months=n, pair_first=first, pair_last=last, pair_months=months)
        for r, flow, code, source, revision, start, end, n, first, last, months in spans
    ]


def corridor_calendar(first, last):
    """Retain gaps in the selected calendar even if every reporter is absent."""
    def index(month):
        year, number = map(int, month.split("-"))
        if year < 1 or not 1 <= number <= 12:
            raise ValueError("Invalid calendar month")
        return year * 12 + number - 1

    return [f"{i // 12:04d}-{i % 12 + 1:02d}" for i in range(index(first), index(last)+1)]


def zero_side(exporter_usd, importer_usd, exporter, importer):
    """Compare reported values only within a known common classification."""
    if exporter_usd is None or importer_usd is None or not exporter or not importer:
        return None
    if not exporter.get("revision") or exporter["revision"] != importer.get("revision"):
        return None
    if exporter_usd == 0 and importer_usd > 0:
        return "export"
    if importer_usd == 0 and exporter_usd > 0:
        return "import"
    return None


def corridor_detail(con, where_sql, params, a, b, origin, destination):
    """Keep both reports for comparison. Count the exporter first, including zero."""
    rows = con.execute(f"""
        WITH bilateral AS (
            SELECT month, hs6, flow, usd, r, p,
                   struct_pack(source_id := source_id, valuation := valuation,
                               re_export_flag := re_export_flag, revision := revision) AS evidence,
                   IF(flow='export', r, p) AS src,
                   IF(flow='export', p, r) AS dst
            FROM keyed WHERE {where_sql}
              AND ((r IN ? AND p IN ?) OR (r IN ? AND p IN ?))
        )
        SELECT month, hs6, src, dst, max(usd) FILTER(flow='export'),
               max(usd) FILTER(flow='import'),
               first(evidence) FILTER(flow='export'), first(evidence) FILTER(flow='import')
        FROM bilateral GROUP BY month, hs6, src, dst ORDER BY month, hs6, src, dst
    """, [*params, a, b, b, a]).fetchall()
    return [
        dict(month=month, hs6=hs6, origin=origin if src in a else destination,
             destination=destination if src in a else origin, exporter_usd=ex,
             importer_usd=im, value_usd=ex if ex is not None else im,
             zero_side=zero_side(ex, im, exporter, importer),
             exporter_evidence=exporter, importer_evidence=importer, **(exporter or importer))
        for month, hs6, src, dst, ex, im, exporter, importer in rows
    ]


def previous_corridor_window(con, product_sql, product_params, a, b, origin, destination,
                             start, end, earliest, rows):
    """Only compare complete, like-for-like reporter and product coverage."""
    def index(month):
        year, number = map(int, month.split("-"))
        return year * 12 + number - 1

    def label(i):
        return f"{i // 12:04d}-{i % 12 + 1:02d}"

    if not rows:
        return None
    length = index(end) - index(start) + 1
    if length <= 0 or index(start) - length < index(earliest):
        return None
    first, last = label(index(start) - length), label(index(start) - 1)
    previous = corridor_detail(con, product_sql + " AND month BETWEEN ? AND ?",
                               [*product_params, first, last], a, b, origin, destination)

    comparable = [field for field in ("revision", "source_id") if all(field in r for r in rows)]

    def profile(records):
        grouped = {}
        for row in records:
            key = (row["origin"], row["hs6"], row["exporter_usd"] is not None, *(row.get(k) for k in comparable))
            grouped.setdefault(key, set()).add(row["month"])
        return grouped

    current, prior = profile(rows), profile(previous)
    if (current.keys() != prior.keys() or
            any(len(months) != length for months in [*current.values(), *prior.values()])):
        return None
    return {"start": first, "end": last,
            "totals": {code: round(sum(r["value_usd"] for r in previous if r["origin"] == code), 2)
                       for code in {r["origin"] for r in previous}}}


def corridor_memory_detail(con, root, vintage, rows, a, b, origin, destination):
    """Match national children to the exact declaration retained in routes."""
    import re
    from memory_intel.orchestration.history import CN8_LABELS

    months = {r["month"] for r in rows if r["hs6"] == "854232"}
    if not months:
        return []
    groups = []
    if vintage and re.fullmatch(r"v[0-9]{8}_[0-9]{6}_cn", vintage):
        groups.append((sorted(str(path) for path in (root / "cn8" / vintage).glob("panel_????-??.parquet")
                              if path.stem[6:] in months),
                       "cn8", "'trade_eurostat_comext'", "NULL::VARCHAR"))
    from memory_intel.orchestration.national import active_national, detail_label
    folder = active_national(root)
    if folder:
        groups.append(([str(p) for p in folder.glob("detail_*.parquet") if p.stem[-7:] in months],
                       "native_code", "source_id", "label"))
    out = []
    for files, code, source, label in groups:
        if not files:
            continue
        detail = con.execute(f"""
            WITH chosen AS (
                SELECT month, reporter, partner, flow, source_id, IF(flow='export', r, p) AS src
                FROM routes WHERE hs6='854232'
                AND ((r IN ? AND p IN ?) OR (r IN ? AND p IN ?))
            ), children AS (
                SELECT month, reporter, partner, flow, {source} AS source_id, {code} AS native,
                       {label} AS subtype, usd FROM read_parquet(?, union_by_name=true)
            )
            SELECT month, src, native, source_id, flow, subtype, round(sum(usd), 2)
            FROM children JOIN chosen USING (month, reporter, partner, flow, source_id)
            WHERE (regexp_full_match(native, '854232[0-9]{{2,4}}')
                   OR (source_id='trade_eurostat_comext' AND native='854232XX'))
              AND isfinite(usd) AND usd>=0
            GROUP BY ALL ORDER BY month, src, native
        """, [a,b,b,a,files]).fetchall()
        out.extend(dict(month=m, origin=origin if src in a else destination, code=native,
                        native_code=native, source_id=source_id,
                        label=detail_label(source_id, flow, native, subtype, m) or CN8_LABELS.get(native, "Other memory"), usd=value)
                   for m,src,native,source_id,flow,subtype,value in detail if m in months)
    return out
