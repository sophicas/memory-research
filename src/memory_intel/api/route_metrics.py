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


def corridor_detail(con, where_sql, params, a, b, origin, destination):
    """Keep both reports for comparison. Count the exporter first, including zero."""
    rows = con.execute(f"""
        WITH bilateral AS (
            SELECT month, hs6, flow, usd, r, p,
                   IF(flow='export', r, p) AS src,
                   IF(flow='export', p, r) AS dst
            FROM keyed WHERE {where_sql}
              AND ((r IN ? AND p IN ?) OR (r IN ? AND p IN ?))
        )
        SELECT month, hs6, src, dst, max(usd) FILTER(flow='export'),
               max(usd) FILTER(flow='import')
        FROM bilateral GROUP BY month, hs6, src, dst ORDER BY month, hs6, src, dst
    """, [*params, a, b, b, a]).fetchall()
    return [
        dict(month=month, hs6=hs6, origin=origin if src in a else destination,
             destination=destination if src in a else origin, exporter_usd=ex,
             importer_usd=im, value_usd=ex if ex is not None else im)
        for month, hs6, src, dst, ex, im in rows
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

    def profile(records):
        grouped = {}
        for row in records:
            key = (row["origin"], row["hs6"], row["exporter_usd"] is not None)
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
    """Match Comext children to the exact declaration retained in routes."""
    import re
    from memory_intel.orchestration.history import CN8_LABELS

    if not vintage or not re.fullmatch(r"v[0-9]{8}_[0-9]{6}_cn", vintage):
        return []
    months = {r["month"] for r in rows if r["hs6"] == "854232"}
    files = sorted(str(path) for path in (root / "cn8" / vintage).glob("panel_????-??.parquet")
                   if path.stem[6:] in months)
    if not files:
        return []
    detail = con.execute("""
        WITH chosen AS (
          SELECT month, reporter, partner, flow, IF(flow='export', r, p) AS src
          FROM routes
          WHERE source_id='trade_eurostat_comext' AND hs6='854232'
            AND ((r IN ? AND p IN ?) OR (r IN ? AND p IN ?))
        )
        SELECT month, src, cn8, round(sum(usd), 2)
        FROM read_parquet(?) JOIN chosen USING (month, reporter, partner, flow)
        WHERE regexp_full_match(cn8, '854232[0-9]{2}') AND isfinite(usd) AND usd>=0
        GROUP BY month, src, cn8 ORDER BY month, src, cn8
    """, [a, b, b, a, files]).fetchall()
    return [dict(month=month, origin=origin if src in a else destination, code=code,
                 label=CN8_LABELS.get(code, "Other memory"), usd=value)
            for month, src, code, value in detail if month in months]
