"""Compact evidence inventory for both declarations of every directed flow.

A missing partner record cannot establish non-trade. Count absent declarations
separately for active and silent reporters, without generating a dense matrix.
"""
from pathlib import Path

import yaml


def mirror_review_threshold() -> float:
    config = Path(__file__).resolve().parents[3] / "config/app.yaml"
    threshold = float(yaml.safe_load(config.read_text(encoding="utf8"))
                      ["validation_thresholds"]["mirror_discrepancy_pct"])
    if not 0 <= threshold <= 200:
        raise ValueError("Invalid mirror review threshold")

    return threshold


def reconciliation(con, output: Path, start: str, end: str, size: int) -> dict:
    threshold = mirror_review_threshold()
    con.read_parquet(str(output / "observations.parquet")).create_view("pair_observations")
    con.read_parquet(str(output / "reporter_calendar.parquet")).create_view("activity")
    # The calendar is a presence index, not evidence of publication or collection success.
    con.execute("""
        CREATE TEMP TABLE active_slots AS
        SELECT DISTINCT reporter, month, hs6, flow FROM activity
        WHERE reporter IN (SELECT code FROM economies)
    """)
    con.execute("""
        COPY (
          WITH calendar AS (
            SELECT strftime(d,'%Y-%m') AS month FROM generate_series(
              strptime($1,'%Y-%m'), strptime($2,'%Y-%m'), INTERVAL 1 MONTH) t(d)
          ), counts AS (
            SELECT month, hs6, flow, count(*) AS declarations,
                   count(*) FILTER(usd=0) AS explicit_zeros
            FROM directed_evidence GROUP BY ALL
          ), reporters AS (
            SELECT month, hs6, flow, count(*) AS active_reporters
            FROM active_slots GROUP BY ALL
          )
          SELECT month, hs6, flow, coalesce(active_reporters,0) AS reporting_economies,
                 coalesce(declarations,0) AS reported, coalesce(explicit_zeros,0) AS reported_zero,
                 reporting_economies * ($3-1) - reported AS partner_absent,
                 ($3-reporting_economies) * ($3-1) AS reporter_absent
          FROM calendar CROSS JOIN products CROSS JOIN (VALUES ('export'),('import')) f(flow)
          LEFT JOIN counts USING(month,hs6,flow) LEFT JOIN reporters USING(month,hs6,flow)
          ORDER BY month, hs6, flow
        ) TO $4 (FORMAT PARQUET, COMPRESSION ZSTD)
    """, [start, end, size, str(output / "declaration_calendar.parquet")])
    calendar = output / "declaration_calendar.parquet"
    reported, zeros, partner, reporter, slots, invalid = con.execute("""
        SELECT sum(reported), sum(reported_zero), sum(partner_absent), sum(reporter_absent),
               count(*), count(*) FILTER(least(reported,partner_absent,reporter_absent)<0 OR
                   reported + partner_absent + reporter_absent <> ?)
        FROM read_parquet(?)
    """, [size * (size - 1), str(calendar)]).fetchone()
    if invalid:
        raise ValueError("Invalid declaration calendar")

    # Only one-sided observations or differences require investigation here.
    # Every other empty cell is reconstructible from the two calendars and sparse observations.
    con.execute("""
        COPY (
          WITH signals AS (
            SELECT o.*,
                   CASE WHEN exporter_usd IS NULL THEN
                            IF(e.reporter IS NULL,'exporter_absent','export_partner_absent')
                        WHEN importer_usd IS NULL THEN
                            IF(i.reporter IS NULL,'importer_absent','import_partner_absent')
                        WHEN nullif(export_revision,'') IS NULL OR nullif(import_revision,'') IS NULL
                            THEN 'unknown_revision'
                        WHEN export_revision <> import_revision THEN 'incompatible_revision'
                        ELSE 'same_revision' END AS comparison,
                   CASE WHEN comparison='same_revision' THEN abs(importer_usd-exporter_usd) END AS gap_usd,
                   200.0 * gap_usd / nullif(abs(exporter_usd)+abs(importer_usd),0) AS symmetric_pct,
                   CASE WHEN export_valuation <> 'unspecified' AND import_valuation <> 'unspecified'
                        THEN export_valuation <> import_valuation END AS different_valuation
            FROM pair_observations o
            LEFT JOIN active_slots e ON e.reporter=o.origin AND e.flow='export'
              AND e.month=o.month AND e.hs6=o.hs6
            LEFT JOIN active_slots i ON i.reporter=o.destination AND i.flow='import'
              AND i.month=o.month AND i.hs6=o.hs6
          )
          SELECT *, CASE WHEN comparison='same_revision' THEN gap_usd
                         ELSE greatest(exporter_usd,importer_usd) END AS review_usd
          FROM signals WHERE comparison <> 'same_revision' OR symmetric_pct > $1
        ) TO $2 (FORMAT PARQUET, COMPRESSION ZSTD)
    """, [threshold, str(output / "review_signals.parquet")])
    path = str(output / "review_signals.parquet")
    # Bound the human review list by product and issue. The full signals remain on disk.
    con.execute("""
        COPY (
          SELECT *, row_number() OVER (
            PARTITION BY hs6, comparison ORDER BY review_usd DESC, month DESC, origin, destination
          ) AS priority FROM read_parquet($1)
          QUALIFY priority <= 25 ORDER BY hs6, comparison, priority
        ) TO $2 (FORMAT PARQUET, COMPRESSION ZSTD)
    """, [path, str(output / "review_queue.parquet")])
    counts = dict(con.execute("""
        SELECT comparison, count(*) FROM read_parquet(?) GROUP BY comparison
    """, [path]).fetchall())
    return dict(declaration_slots=slots * size * (size-1), reported=reported, reported_zero=zeros,
                partner_absent=partner, reporter_absent=reporter,
                mirror_review_threshold_pct=threshold, review_counts=counts)
