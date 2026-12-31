"""One immutable DuckDB database per active monthly history vintage."""
import hashlib
import json
from pathlib import Path
from threading import Lock


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _inputs(files):
    # Stable across staging and Cloud Run mount locations.
    return [[Path(*Path(f).parts[-3:]).as_posix(), _digest(Path(f))] for f in files]


def prepare_history(data):
    """Materialize the exact public counting modes once, in a disposable bundle."""
    files = []
    for name in ("history", "national"):
        pointer = data / name / "active.txt"
        if pointer.is_file():
            folder = pointer.parent / pointer.read_text(encoding="ascii").strip()
            if folder.resolve().parent != pointer.parent.resolve():
                raise ValueError("Invalid panel directory")
            files.extend(sorted(map(str, folder.glob("panel_*.parquet"))))
    if not files:
        raise ValueError("No public history to prepare")
    folder = data / "history" / "prepared"
    folder.mkdir()
    output = folder / "resolved.parquet"
    with HistoryPanel()._build(files) as db:
        if db.execute("SELECT 1 FROM keyed WHERE source_id='trade_un_comtrade' LIMIT 1").fetchone():
            raise ValueError("Restricted declarations cannot be prepared for Cloud Run")
        # Both tables are already unique on this key. Reuse the exact route decision.
        db.execute("""
            COPY (SELECT k.*, selected.flow IS NOT NULL AS in_routes
                  FROM keyed k LEFT JOIN routes selected USING (month, hs6, r, p, flow))
            TO ? (FORMAT PARQUET, COMPRESSION ZSTD)
        """, [str(output)])
    metadata = dict(inputs=_inputs(files), sha256=_digest(output), builder=_digest(Path(__file__)))
    (folder / "manifest.json").write_text(json.dumps(metadata), encoding="utf8")



class HistoryPanel:
    """Serve independent cursors so concurrent API calls never share query state."""

    def __init__(self, preview_rows=None, *, prepared=None):
        self.prepared = prepared
        self.preview_rows = preview_rows
        self._lock = Lock()
        self._key = None
        self._db = None

    def _load_prepared(self, db, files):
        if self.prepared is None or self.preview_rows:
            return False
        output = self.prepared / "resolved.parquet"
        try:
            meta = json.loads((self.prepared / "manifest.json").read_text(encoding="utf8"))
            if (meta["builder"] != _digest(Path(__file__)) or meta["inputs"] != _inputs(files)
                    or meta["sha256"] != _digest(output)):
                return False
        except (OSError, ValueError, KeyError, TypeError):
            return False
        db.read_parquet(str(output)).create_view("resolved")
        db.execute("CREATE VIEW keyed AS SELECT * EXCLUDE(in_routes) FROM resolved")
        db.execute("CREATE VIEW routes AS SELECT * EXCLUDE(in_routes) FROM resolved WHERE in_routes")
        db.execute("CREATE VIEW declarations AS SELECT * EXCLUDE(r,p) FROM keyed")
        return True

    def _build(self, files):
        import os

        import duckdb

        threads = max(1, int(os.getenv("MEMORY_INTEL_DUCKDB_THREADS", "2")))
        memory_limit = os.getenv("MEMORY_INTEL_DUCKDB_MEMORY_LIMIT", "512MB")
        db = duckdb.connect(config={"threads": threads, "memory_limit": memory_limit})
        try:
            if self._load_prepared(db, files):
                return db
            # Restrict the panel to individual, directed HS6 declarations.
            # Nulls cannot displace a mirror. A reported zero remains a value.
            db.execute("""
                CREATE TABLE candidates AS
                SELECT month, reporter, partner, hs6, flow, revision, euros, usd, IF(kg_estimated, NULL, kg) AS kg,
                       coalesce(source_id, 'trade_eurostat_comext') AS source_id,
                       coalesce(valuation, CASE
                           WHEN coalesce(source_id,'trade_eurostat_comext') <> 'trade_eurostat_comext'
                               THEN 'unspecified'
                           WHEN flow='export' THEN 'FOB' ELSE 'CIF' END) AS valuation,
                       coalesce(native_currency, IF(euros IS NOT NULL, 'EUR','USD')) AS native_currency,
                       coalesce(native_value, euros, usd) AS native_value,
                       qty, qty_unit, coalesce(kg_estimated, false) AS kg_estimated,
                       coalesce(re_export_flag, 'unspecified') AS re_export_flag
                FROM (
                    SELECT * FROM read_parquet(?, union_by_name=true)
                    UNION ALL BY NAME
                    SELECT NULL::DOUBLE euros, NULL::DOUBLE kg, NULL::VARCHAR native_currency, NULL::DOUBLE native_value, NULL::VARCHAR source_id, NULL::VARCHAR valuation,
                           NULL::DOUBLE qty, NULL::VARCHAR qty_unit,
                           NULL::BOOLEAN kg_estimated, NULL::VARCHAR re_export_flag
                    WHERE false
                )
                WHERE usd IS NOT NULL AND isfinite(usd) AND usd >= 0
                  AND flow IN ('export', 'import')
                  AND coalesce(re_export_flag,'unspecified') <> 're_export_only'
                  AND regexp_full_match(hs6, '[0-9]{6}')
                  AND regexp_full_match(reporter, '[A-Z]{2}')
                  AND regexp_full_match(partner, '[A-Z]{2}')
                  AND reporter NOT IN ('EU','EA','WW','XX','ZZ','XC','XL','XW')
                  AND partner NOT IN ('EU','EA','WW','XX','ZZ','XC','XL','XW')
                  AND (reporter NOT LIKE 'Q%' OR reporter = 'QA')
                  AND (partner NOT LIKE 'Q%' OR partner = 'QA')
            """, [files])
            if self.preview_rows:
                import pyarrow as pa

                db.register("preview", pa.Table.from_pylist(self.preview_rows))
                db.execute("""
                    INSERT INTO candidates
                    SELECT month, reporter, partner, hs6, flow, revision,
                           NULL, usd, IF(kg_estimated, NULL, kg), source, valuation, 'USD', usd,
                           NULL, NULL, kg_estimated, 'unspecified'
                    FROM preview
                    WHERE usd IS NOT NULL
                """)
                db.unregister("preview")
            # Retain native codes for the evidence table. Match aliases only
            # in the internal keys used to identify the two sides.
            db.execute("""
                CREATE VIEW raw_keys AS SELECT *,
                  CASE reporter WHEN 'EL' THEN 'GR' WHEN 'UK' THEN 'GB'
                                WHEN 'XS' THEN 'RS' ELSE reporter END AS r,
                  CASE partner WHEN 'EL' THEN 'GR' WHEN 'UK' THEN 'GB'
                               WHEN 'XS' THEN 'RS' ELSE partner END AS p
                FROM candidates
            """)
            conflict = db.execute("""
                SELECT 1 FROM raw_keys GROUP BY month, hs6, r, p, flow, source_id
                HAVING count(*) > 1 OR r=p LIMIT 1
            """).fetchone()
            if conflict:
                raise ValueError("Duplicate or self-reported HS6 corridor in history panel")
            # Resolve competing declarations before building either counting mode.
            db.execute("""
                CREATE TABLE keyed AS SELECT * FROM raw_keys
                QUALIFY row_number() OVER (
                    PARTITION BY month, hs6, r, p, flow
                    ORDER BY CASE
                      WHEN source_id IN ('trade_us_census','trade_jp_estat',
                           'trade_sg_singstat','trade_hk_csd','trade_tw_customs',
                           'trade_eurostat_comext') THEN 1
                      WHEN source_id='trade_un_comtrade' THEN 6 ELSE 5 END, source_id
                ) = 1
            """)
            db.execute("DROP VIEW raw_keys")
            db.execute("DROP TABLE candidates")
            db.execute("CREATE VIEW declarations AS SELECT * EXCLUDE(r,p) FROM keyed")
            # Suppress the import only when its exact reverse declaration is
            # present. Resolve this BEFORE applying user filters or pagination.
            db.execute("""
                CREATE TABLE routes AS
                SELECT * FROM keyed WHERE flow='export'
                UNION ALL
                SELECT i.* FROM keyed i
                ANTI JOIN keyed e ON e.flow='export' AND e.month=i.month
                  AND e.hs6=i.hs6 AND e.r=i.p AND e.p=i.r
                WHERE i.flow='import'
            """)
            return db
        except Exception:
            db.close()
            raise

    def cursor(self, files, counting):
        if counting not in ("routes", "declarations"):
            raise ValueError("Unknown counting rule")
        key = tuple(files)
        with self._lock:
            if self._key != key:
                self._db = self._build(files)
                self._key = key
            cursor = self._db.cursor()
        # A cursor-local view also keeps the counting mode isolated per request.
        projection = "* EXCLUDE (r, p)" if counting == "routes" else "*"
        cursor.execute(f"CREATE TEMP VIEW panel AS SELECT {projection} FROM {counting}")
        return cursor

def comparable_trend(con, where_sql, params, counting):
    """Hold reporter/product/flow availability fixed, then resolve mirrors.

    Dropping incomplete reporters after deduplication would also remove the
    partner imports that filled their gaps in other months.
    """
    coverage = con.execute(f"""
        SELECT r, hs6, flow, count(DISTINCT month), min(month), max(month), list(DISTINCT month)
        FROM keyed WHERE {where_sql} GROUP BY r, hs6, flow ORDER BY r, hs6, flow
    """, params).fetchall()
    if not coverage:
        return None
    lo = min(row[4] for row in coverage)
    hi = max(row[5] for row in coverage)
    expected = (int(hi[:4])-int(lo[:4]))*12 + int(hi[-2:])-int(lo[-2:])+1
    incomplete = sorted({r for r, _, _, n, _, _, _ in coverage if n != expected})
    if not incomplete:
        return None
    eligible = {r for r, _, _, n, _, _, _ in coverage if n == expected}
    # Compare reporter/product/flow cells before deduplication. A partner's
    # import can otherwise hide the disappearance of an export report.
    observed = {}
    for reporter, product, flow, _, _, _, months in coverage:
        for month in months:
            observed.setdefault(month, set()).add((reporter, product, flow))
    changes = {}
    for month, cells in sorted(observed.items()):
        year, number = map(int, month.split("-"))
        prior = f"{year - (number == 1):04d}-{number - 1 if number > 1 else 12:02d}"
        if prior in observed and observed[prior] != cells:
            changes[month] = {
                "lost": sorted({c[0] for c in observed[prior] - cells}),
                "added": sorted({c[0] for c in cells - observed[prior]}),
            }
    # Keep only cells present in every calendar month, including reported zeros.
    mirror = "" if counting == "declarations" else """
        WHERE d.flow='export' OR NOT EXISTS (
            SELECT 1 FROM stable e WHERE e.flow='export' AND e.month=d.month
              AND e.hs6=d.hs6 AND e.r=d.p AND e.p=d.r
        )
    """
    result = con.execute(f"""
        WITH filtered AS (SELECT * FROM keyed WHERE {where_sql}),
        full_cells AS (
          SELECT r, hs6, flow FROM filtered GROUP BY r, hs6, flow
          HAVING COUNT(DISTINCT month)=?
        ), stable AS (SELECT f.* FROM filtered f JOIN full_cells USING (r,hs6,flow))
        SELECT d.month, SUM(IF(d.flow='export',d.usd,0)),
               SUM(IF(d.flow='import',d.usd,0)), SUM(d.usd)
        FROM stable d {mirror} GROUP BY d.month ORDER BY d.month
    """, [*params, expected]).fetchall()
    return {
        "reporter_count": len(eligible),
        "incomplete_reporters": incomplete,
        "coverage_changes": changes,
        "monthly": [dict(period_key=m, export_usd=round(x, 2), import_usd=round(i, 2),
                         total_usd=round(total, 2)) for m, x, i, total in result],
    }
