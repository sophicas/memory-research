"""Compare like-for-like national releases without combining incompatible amounts."""
from collections import Counter
import json
import math
from pathlib import Path
import re

import duckdb


def _active(root, section):
    parent = root / section
    version = (parent / "active.txt").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", version):
        raise ValueError("Invalid revision input pointer")
    return parent / version


def _financials(root):
    path = _active(root, "context").with_suffix(".json")
    rows = json.loads(path.read_text(encoding="utf8"))["financials"]
    result = {}
    for row in rows:
        key = tuple(row.get(field) for field in
                    ("source", "company", "period", "metric", "basis", "unit", "start"))
        if key in result or not all(key[:4]):
            raise ValueError("Ambiguous financial observation")
        value = row.get("value")
        if value is not None and not math.isfinite(value):
            raise ValueError("Invalid financial amount")
        result[key] = value
    return result


def _compare_financials(previous, current, output):
    before, after = _financials(previous), _financials(current)
    counts = Counter()
    with (output / "financial_changes.jsonl").open("w", encoding="utf8") as out:
        for key in sorted(before.keys() | after.keys(), key=str):
            old, new = before.get(key), after.get(key)
            if key not in before:
                status = "added"
            elif key not in after:
                status = "removed"
            elif old == new:
                status = "unchanged"
            elif old is None:
                status = "newly_reported"
            elif new is None:
                status = "withdrawn"
            else:
                status = "revised"
            counts[status] += 1
            if status == "unchanged":
                continue
            item = dict(zip(("source", "company", "period", "metric", "basis", "unit", "start"), key))
            item.update(status=status, previous=old, current=new,
                        delta=new-old if old is not None and new is not None else None)
            print(json.dumps(item, ensure_ascii=False, allow_nan=False), file=out)
    return dict(counts)


def _compare_shards(db, old, new, kind, output):
    code = "hs6" if kind == "panel" else "native_code"
    currency, amount, classification = (("native_currency", "native_value", "revision")
                                        if kind == "panel" else ("currency", "amount", "label"))
    keys = "month, reporter, partner, flow, product"
    for name, folder in (("prior", old), ("candidate", new)):
        files = sorted(map(str, folder.glob(f"{kind}_*.parquet")))
        if not files:
            raise ValueError(f"No {kind} shards for {name}")
        db.execute(f"""
            CREATE OR REPLACE TEMP TABLE {name} AS
            SELECT month, reporter, partner, flow, {code} AS product, source_id, valuation,
                   {currency} AS currency, {amount} AS native_amount, usd,
                   {classification} AS classification
            FROM read_parquet(?, union_by_name=true)
        """, [files])
        if db.execute(f"""
            SELECT 1 FROM {name} GROUP BY {keys}
            HAVING count(*) <> 1 OR count(usd) <> 1 OR count(native_amount) <> 1
                OR month IS NULL OR reporter IS NULL OR partner IS NULL
                OR flow IS NULL OR product IS NULL LIMIT 1
        """).fetchone():
            raise ValueError(f"Ambiguous {kind} observation in {name}")
    db.execute(f"""
        CREATE OR REPLACE TEMP VIEW changes AS
        SELECT {keys}, a.source_id AS previous_source, b.source_id AS current_source,
               a.valuation AS previous_valuation, b.valuation AS current_valuation,
               a.currency AS previous_currency, b.currency AS current_currency,
               a.classification AS previous_classification, b.classification AS current_classification,
               a.native_amount AS previous_native, b.native_amount AS current_native,
               a.usd AS previous_usd, b.usd AS current_usd,
               CASE WHEN a.month IS NULL THEN 'added'
                    WHEN b.month IS NULL THEN 'removed'
                    WHEN a.source_id IS DISTINCT FROM b.source_id
                      OR a.valuation IS DISTINCT FROM b.valuation
                      OR a.currency IS DISTINCT FROM b.currency
                      OR a.classification IS DISTINCT FROM b.classification THEN 'basis_changed'
                    WHEN a.native_amount <> b.native_amount THEN 'revised'
                    WHEN abs(a.usd-b.usd) > 0.005 THEN 'conversion_changed'
                    ELSE 'unchanged' END AS status,
               CASE WHEN status IN ('revised','conversion_changed') THEN b.usd-a.usd END AS delta_usd
        FROM prior a FULL OUTER JOIN candidate b USING ({keys})
    """)
    db.execute("""COPY (SELECT * FROM changes WHERE status <> 'unchanged')
                  TO ? (FORMAT PARQUET, COMPRESSION ZSTD)""", [str(output / f"{kind}_changes.parquet")])
    return dict(db.execute("SELECT status,count(*) FROM changes GROUP BY status").fetchall())


def compare(previous: Path, current: Path, output: Path, *, candidate_vintage=None):
    old = _active(previous, "national")
    if candidate_vintage is None:
        new = _active(current, "national")
    elif re.fullmatch(r"v[0-9]{8}_[0-9]{6}", candidate_vintage):
        new = current / "national" / candidate_vintage
    else:
        raise ValueError("Invalid staged vintage")
    output.mkdir(exist_ok=False, parents=True)
    report = dict(before=old.name, after=new.name,
                  previous_context=_active(previous, "context").name,
                  current_context=_active(current, "context").name)
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        for kind in ("panel", "detail"):
            report[kind] = _compare_shards(db, old, new, kind, output)
    report["financials"] = _compare_financials(previous, current, output)
    report["lost_trade_records"] = sum(report[k].get("removed", 0) for k in ("panel","detail"))
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


def check_release(previous: Path, current: Path, output: Path, *, candidate_vintage=None):
    report = compare(previous, current, output, candidate_vintage=candidate_vintage)
    if report["lost_trade_records"]:
        raise ValueError("Historical national records disappeared. Inspect the private revision report.")
    return report
