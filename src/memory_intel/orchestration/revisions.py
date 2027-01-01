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
    from .twse import canonical_income

    path = _active(root, "context").with_suffix(".json")
    rows = json.loads(path.read_text(encoding="utf8"))["financials"]
    result = {}
    for row in rows:
        row = canonical_income(row)
        key = tuple(row.get(field) for field in
                    ("source", "company", "period", "metric", "basis", "unit", "start"))
        if key in result or not all(key[:4]):
            raise ValueError("Ambiguous financial observation")
        value = row.get("value")
        if value is not None and not math.isfinite(value):
            raise ValueError("Invalid financial amount")
        result[key] = row
    return result


def _compare_financials(previous, current, output):
    before, after = _financials(previous), _financials(current)
    counts = Counter()
    with (output / "financial_changes.jsonl").open("w", encoding="utf8") as out:
        for key in sorted(before.keys() | after.keys(), key=str):
            prior, current_row = before.get(key, {}), after.get(key, {})
            old, new = prior.get("value"), current_row.get("value")
            if key not in before:
                status = "added"
            elif key not in after:
                status = "removed"
            elif prior.get("scope") != current_row.get("scope"):
                status = "scope_changed"
            elif old == new:
                if prior.get("filing") != current_row.get("filing"):
                    status = "refiled"
                elif any(prior.get(k) != current_row.get(k) for k in (
                        "concept", "source_date", "prior_filings", "cumulative_inputs", "input_filings", "debt_inputs", "includes_finance_leases", "calculated")):
                    status = "evidence_changed"
                else:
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
                        previous_filing=prior.get("filing"), current_filing=current_row.get("filing"),
                        previous_scope=prior.get("scope"), current_scope=current_row.get("scope"),
                        delta=new-old if status == "revised" else None)
            print(json.dumps(item, ensure_ascii=False, allow_nan=False), file=out)
    return dict(counts)


DISCLOSURE_KEY = ("company_id", "basis", "period", "metric", "start")
DISCLOSURE_SCOPE = ("source", "unit", "currency", "scope")


def _disclosures(root):
    from .disclosures import load_disclosures

    path = root / "disclosures" / "active.json"
    if not path.exists():
        return None, {}
    raw = json.loads(path.read_text(encoding="utf8"))
    manifest = load_disclosures(root)
    if not manifest.get("vintage") or len(manifest["records"]) != len(raw["records"]):
        raise ValueError("Invalid disclosure manifest")
    index = {}
    for row in manifest["records"]:
        key = tuple(row.get(k) for k in DISCLOSURE_KEY)
        if key in index or not all(isinstance(field, str) and field for field in key[:4]):
            raise ValueError("Ambiguous disclosure observation")
        if isinstance(row["value"], bool) or not math.isfinite(row["value"]):
            raise ValueError("Invalid disclosure value")
        if key[0] == "TW:8299" and row["source"] != "TPEx MOPS":
            raise ValueError("Unexpected Phison exchange")
        index[key] = row
    return manifest["vintage"], index


def _compare_disclosures(previous, current, output):
    old_id, before = _disclosures(previous)
    new_id, after = _disclosures(current)
    counts = Counter()
    history_losses = 0
    with (output / "disclosure_changes.jsonl").open("w", encoding="utf8") as out:
        for key in sorted(before.keys() | after.keys(), key=str):
            old, new = before.get(key), after.get(key)
            comparable = old is not None and new is not None and all(old.get(k) == new.get(k) for k in DISCLOSURE_SCOPE)
            if not old:
                status = "added"
            elif not new:
                status = "removed"
            elif not comparable:
                status = "basis_changed"
            elif old["value"] != new["value"]:
                status = "revised"
            elif bool(old.get("retained")) != bool(new.get("retained")):
                status = "retained" if new.get("retained") else "resumed"
            elif old.get("filing") != new.get("filing"):
                status = "refiled"
            elif old.get("revisions", []) != new.get("revisions", []):
                status = "evidence_changed"
            else:
                status = "unchanged"
            lost = False
            if old and key[0].startswith("TW:"):
                lost = not comparable
                if comparable:
                    history = [(r.get("source_date"), r["value"]) for r in old.get("revisions", [])]
                    if status == "revised":
                        history.append((old.get("source_date"), old["value"]))
                    updated = [(r.get("source_date"), r["value"]) for r in new.get("revisions", [])]
                    lost = updated[:len(history)] != history
                    prior_date, next_date = old.get("source_date"), new.get("source_date")
                    if prior_date and (not next_date or next_date < prior_date):
                        lost = True
                    if status == "revised" and (not next_date or prior_date == next_date):
                        lost = True
                history_losses += int(lost)
            if lost and status == "unchanged":
                status = "evidence_regressed"
            counts[status] += 1
            if status == "unchanged":
                continue
            item = dict(zip(DISCLOSURE_KEY, key))
            item.update(status=status, history_loss=lost,
                        delta=new["value"]-old["value"] if comparable else None)
            for label, row in (("previous", old), ("current", new)):
                item[label] = {k: row.get(k) for k in (*DISCLOSURE_SCOPE, "value", "source_date",
                                                       "filing", "retained")} if row else None
            print(json.dumps(item, ensure_ascii=False, allow_nan=False), file=out)
    phison = [r for r in after.values() if r["company_id"] == "TW:8299" and r["basis"] == "month"
              and r["metric"] == "Revenue" and r["unit"] == r["currency"] == "TWD"]
    latest = max(phison, key=lambda r: r["period"], default=None)
    return dict(previous=old_id, current=new_id, counts=dict(counts),
                retained=sum(bool(r.get("retained")) for r in after.values()),
                history_losses=history_losses, phison_latest=latest["period"] if latest else None,
                phison_status=("retained" if latest.get("retained") else "reported") if latest else "missing")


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
    report["disclosures"] = _compare_disclosures(previous, current, output)
    report["lost_trade_records"] = sum(report[k].get("removed", 0) for k in ("panel","detail"))
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


def check_release(previous: Path, current: Path, output: Path, *, candidate_vintage=None):
    report = compare(previous, current, output, candidate_vintage=candidate_vintage)
    if candidate_vintage and report["disclosures"]["history_losses"]:
        raise ValueError("Taiwan disclosure history disappeared. Inspect the private revision report.")
    if report["lost_trade_records"]:
        raise ValueError("Historical national records disappeared. Inspect the private revision report.")
    return report
