"""Read-only inventory of collected declarations. No assertions of source availability."""
import json
import re
from contextlib import contextmanager
from typing import Literal

from fastapi import HTTPException, Query

from memory_intel.orchestration.asia import PRODUCTS, PROXIES
from memory_intel.derived.indicators import sym_pct_diff
from memory_intel.orchestration.pair_audit import mirror_review_threshold


def _month_index(month: str) -> int:
    year, number = map(int, month.split("-"))
    return 12 * year + number - 1


def _missing_months(periods: list[str]) -> list[str]:
    """Only holes between reported months, excluding pre- and post-coverage."""
    return [
        f"{n // 12:04d}-{n % 12 + 1:02d}"
        for left, right in zip(periods, periods[1:])
        for n in range(_month_index(left) + 1, _month_index(right))
    ]


def declaration_status(value, active):
    if value is None:
        return "partner_absent" if active else "reporter_absent"
    return "reported_zero" if value == 0 else "reported"


def records(result):
    names = [col[0] for col in result.description]
    return [dict(zip(names, row)) for row in result.fetchall()]


def register_coverage(app, root, data, panel, national, national_files, extra):
    from memory_intel.orchestration.jp_trade import provisional_imports
    jp_provisional = provisional_imports(national)

    @contextmanager
    def inventory(hs6):
        if hs6 not in PRODUCTS + PROXIES:
            raise HTTPException(422, "Unsupported HS6")
        pointer = data / "history/active.txt"
        vintage = pointer.read_text(encoding="ascii").strip() if pointer.is_file() else ""
        files = []
        if vintage:
            if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", vintage):
                raise HTTPException(404, "Invalid history vintage")
            files = sorted(map(str, (pointer.parent / vintage).glob("panel_*.parquet")))
            if not files:
                raise HTTPException(404, "Missing history shards")
        files += national_files + extra
        if not files:
            raise HTTPException(404, "No active panels")
        codes = sorted(json.loads((root / "config/geography/iso3166.json").read_text()))
        meta = dict(scope="collected_only", hs6=hs6, history_vintage=vintage or None,
                    national_vintage=national.name if national else None, economies=len(codes),
                    restricted=bool(extra or panel.preview_rows is not None))
        with panel.cursor(files, "declarations") as db:
            # Only the validated, fixed product whitelist is interpolated in the view.
            db.execute(f"""CREATE TEMP VIEW product AS
                SELECT *, IF(flow='export',r,p) AS origin, IF(flow='export',p,r) AS destination
                FROM keyed WHERE hs6='{hs6}'""")
            if jp_provisional:
                meta["provisional_jp_imports"] = [m for m, in db.execute("""
                    SELECT DISTINCT month FROM product WHERE month IN ?
                      AND source_id='trade_jp_estat' AND flow='import' ORDER BY month
                """, [jp_provisional]).fetchall()]
            yield db, codes, meta

    @app.get("/api/coverage/summary")
    def summary(hs6: str = "854232"):
        with inventory(hs6) as (db, codes, meta):
            row = records(db.execute("""
                SELECT min(month) AS first_seen, max(month) AS last_seen,
                       count(DISTINCT month) AS observed_months, count(*) AS declarations,
                       count(DISTINCT r) AS reporters, count(*) FILTER(usd=0) AS reported_zeros,
                       count(DISTINCT (origin,destination)) FILTER(
                         list_contains(?,origin) AND list_contains(?,destination)) AS observed_pairs
                FROM product""", [codes, codes]))[0]
            calendar = records(db.execute("""
                SELECT min(month) AS start_month, max(month) AS end_month,
                       date_diff('month', strptime(min(month),'%Y-%m'),
                                 strptime(max(month),'%Y-%m'))+1 AS months
                FROM keyed"""))[0]
            return dict(meta, **row, calendar=calendar, codes=codes,
                        review_threshold_pct=mirror_review_threshold(),
                        possible_pairs=len(codes)*(len(codes)-1))

    @app.get("/api/coverage/countries")
    def countries(hs6: str = "854232"):
        with inventory(hs6) as (db, _, meta):
            rows = records(db.execute("""
                SELECT r AS reporter, source_id, flow, revision, min(month) AS first_seen,
                       max(month) AS last_seen, count(DISTINCT month) AS observed_months,
                       count(DISTINCT p) AS partners,
                       list(DISTINCT month ORDER BY month) AS periods
                FROM product GROUP BY ALL ORDER BY reporter, source_id, flow, first_seen, revision"""))
            # A retired HS revision ending early is not a stale source. Combine
            # presence only, never amounts, across revisions of one declaration series.
            series = {}
            for row in rows:
                key = (row["reporter"], row["source_id"], row["flow"])
                periods = row.pop("periods")
                row["internal_gaps"] = _missing_months(periods)
                series.setdefault(key, set()).update(periods)
            latest = db.execute("SELECT max(month) FROM keyed").fetchone()[0]
            freshness = []
            for (reporter, source, flow), observed in series.items():
                months = sorted(observed)
                freshness.append(dict(
                    reporter=reporter, source_id=source, flow=flow,
                    first_seen=months[0], last_seen=months[-1], observed_months=len(months),
                    internal_gaps=_missing_months(months),
                    months_behind_calendar=_month_index(latest) - _month_index(months[-1]),
                ))
            return dict(meta, rows=rows, freshness=freshness, calendar_end=latest)

    @app.get("/api/coverage/reporter-gaps")
    def reporter_gaps(reporter: str, flow: str, hs6: str = "854232"):
        with inventory(hs6) as (db, codes, meta):
            if reporter not in codes or flow not in ("export", "import"):
                raise HTTPException(422, "Invalid reporter or flow")
            opposite = "import" if flow == "export" else "export"
            rows = records(db.execute("""
                WITH bounds AS (
                    SELECT strptime(min(month),'%Y-%m') AS lo, strptime(max(month),'%Y-%m') AS hi
                    FROM keyed
                ), calendar AS (
                    SELECT strftime(dt,'%Y-%m') AS month FROM bounds,
                        generate_series(lo,hi,INTERVAL 1 MONTH) AS dates(dt)
                ), direct AS (
                    SELECT DISTINCT month FROM product WHERE r=? AND flow=?
                ), mirrors AS (
                    SELECT month, list(struct_pack(reporter:=r, usd:=usd, source_id:=source_id,
                        revision:=revision, valuation:=valuation) ORDER BY usd DESC,r) AS partners
                    FROM product WHERE p=? AND flow=? AND list_contains(?,r) AND r<>?
                    GROUP BY month
                )
                SELECT month, coalesce(partners, []) AS partners
                FROM calendar ANTI JOIN direct USING(month) LEFT JOIN mirrors USING(month)
                ORDER BY month DESC
            """, [reporter, flow, reporter, opposite, codes, reporter]))
            return dict(meta, reporter=reporter, flow=flow, partner_flow=opposite, rows=rows, total=len(rows))

    @app.get("/api/coverage/matrix")
    def matrix(hs6: str = "854232", origin: str = "", destination: str = "",
               sort: Literal["alpha", "observed"] = "alpha", active: bool = False,
               limit: int = Query(50, ge=1, le=500),
               offset: int = Query(0, ge=0)):
        with inventory(hs6) as (db, codes, meta):
            if origin and origin not in codes:
                raise HTTPException(422, "Unknown ISO2 origin")
            if destination and (destination not in codes or destination == origin):
                raise HTTPException(422, "Invalid ISO2 destination")
            origins = [origin] if origin else codes
            destinations = [destination] if destination else codes
            # Sort the complete filtered set before paging. Include unobserved
            # routes unless the caller explicitly requests active pairs only.
            ordering = ("observed_months DESC, exports+imports DESC, "
                        if sort == "observed" else "") + "origin, destination"
            db.execute("""
                CREATE TEMP TABLE coverage_routes AS
                WITH counts AS (
                    SELECT origin, destination, min(month) AS first_seen, max(month) AS last_seen,
                           count(DISTINCT month) AS observed_months,
                           count(*) FILTER(flow='export') AS exports,
                           count(*) FILTER(flow='import') AS imports
                    FROM product GROUP BY origin, destination
                )
                SELECT origin, destination, first_seen, last_seen,
                       coalesce(observed_months, 0) AS observed_months,
                       coalesce(exports, 0) AS exports, coalesce(imports, 0) AS imports
                FROM (SELECT unnest(?) AS origin) o
                CROSS JOIN (SELECT unnest(?) AS destination) d
                LEFT JOIN counts USING(origin, destination)
                WHERE origin <> destination AND (NOT ? OR observed_months > 0)
            """, [origins, destinations, active])
            total = db.execute("SELECT count(*) FROM coverage_routes").fetchone()[0]
            rows = records(db.execute(
                f"SELECT * FROM coverage_routes ORDER BY {ordering} LIMIT ? OFFSET ?",
                [limit, min(offset, total)],
            ))
            return dict(meta, rows=rows, total=total, offset=offset, limit=limit,
                        sort=sort, active=active)

    def series(origin, destination, hs6):
        with inventory(hs6) as (db, codes, meta):
            if origin == destination or origin not in codes or destination not in codes:
                raise HTTPException(422, "Two distinct ISO2 codes required")
            rows = records(db.execute("""
                WITH dates AS (
                  SELECT strftime(d,'%Y-%m') AS month FROM generate_series(
                    (SELECT min(strptime(month,'%Y-%m')) FROM keyed),
                    (SELECT max(strptime(month,'%Y-%m')) FROM keyed), INTERVAL 1 MONTH) t(d)
                ), evidence AS (
                  SELECT month, flow, p, usd, revision, source_id, valuation,
                         IF(flow='export',p=$2,p=$1) AS relevant
                  FROM product WHERE (r=$1 AND flow='export') OR (r=$2 AND flow='import')
                )
                SELECT month, count(*) FILTER(flow='export')>0 AS exporter_active,
                       count(*) FILTER(flow='import')>0 AS importer_active,
                       max(usd) FILTER(flow='export' AND relevant) AS exporter_usd,
                       max(usd) FILTER(flow='import' AND relevant) AS importer_usd,
                       max(revision) FILTER(flow='export' AND relevant) AS export_revision,
                       max(revision) FILTER(flow='import' AND relevant) AS import_revision,
                       max(source_id) FILTER(flow='export' AND relevant) AS export_source,
                       max(source_id) FILTER(flow='import' AND relevant) AS import_source,
                       max(valuation) FILTER(flow='export' AND relevant) AS export_valuation,
                       max(valuation) FILTER(flow='import' AND relevant) AS import_valuation
                FROM dates LEFT JOIN evidence USING(month) GROUP BY month ORDER BY month
            """, [origin, destination]))
            for row in rows:
                direct, mirror = row["exporter_usd"], row["importer_usd"]
                row["status"] = ("reported_zero" if direct == 0 else "reported" if direct is not None
                                 else "mirror_reported" if mirror is not None else "no_loaded_record")
                row["export_status"] = declaration_status(direct, row["exporter_active"])
                row["import_status"] = declaration_status(mirror, row["importer_active"])
                a, b = row["export_revision"], row["import_revision"]
                row["comparison"] = ("unpaired" if direct is None or mirror is None else
                                     "unknown_revision" if not a or not b else
                                     "same_revision" if a == b else "incompatible_revision")
                row["import_minus_export_usd"] = (
                    mirror - direct if row["comparison"] == "same_revision" else None)
                pct = sym_pct_diff(direct, mirror) if row["comparison"] == "same_revision" else None
                row["symmetric_pct"] = abs(pct) if pct is not None else None
                ex, im = row["export_valuation"], row["import_valuation"]
                row["different_valuation"] = (
                    ex != im if ex and im and "unspecified" not in (ex, im) else None)
            return dict(meta, origin=origin, destination=destination, rows=rows)

    @app.get("/api/coverage/pair")
    def pair(origin: str, destination: str, hs6: str = "854232"):
        return series(origin, destination, hs6)

    @app.get("/api/coverage/gaps")
    def gaps(origin: str, destination: str, hs6: str = "854232"):
        result = series(origin, destination, hs6)
        result["rows"] = [r for r in result["rows"] if r["import_minus_export_usd"] != 0]
        return result

    @app.get("/api/coverage/revisions")
    def revisions(hs6: str = "854232"):
        with inventory(hs6) as (db, _, meta):
            rows = records(db.execute("""
                SELECT source_id, revision, min(month) AS first_seen, max(month) AS last_seen,
                       count(DISTINCT month) AS observed_months, count(*) AS declarations
                FROM product GROUP BY ALL ORDER BY first_seen, source_id, revision"""))
            return dict(meta, rows=rows)
