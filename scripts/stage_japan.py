"""Stage a pinned Japanese memory extension in a fresh, isolated data tree."""
import json
from pathlib import Path
import shutil
import sys

import duckdb
from fastapi.testclient import TestClient

from scripts.rehearse_japan import MONTHS, digest
from scripts.compare_japan_live import controls, fingerprint
from scripts.compare_cn8_live import VINTAGE as LIVE_EU
from memory_intel.api.route_metrics import corridor_detail
from memory_intel.orchestration.history_panel import prepare_history
from memory_intel.orchestration.national import active_national

VINTAGE = "v20270101_104611"
BASE = "v20261231_075853"
EU = "v20261231_091623"


def verify_conflicts(db):
    """Reconcile importer amounts with API evidence and explicit zero-valued native fields."""
    cases = db.execute("""
        SELECT e.month, e.p, i.usd, e.revision, count(d.amount), sum(d.amount)
        FROM keyed e JOIN keyed i ON e.month=i.month AND e.p=i.r AND e.r=i.p AND e.hs6=i.hs6
        LEFT JOIN children d ON d.partner=e.p AND d.month=e.month AND d.flow=e.flow
        WHERE e.r='JP' AND e.month<'2017-01' AND e.flow='export' AND e.usd=0
          AND i.usd>0 AND i.flow='import' AND e.hs6='854232'
          AND e.in_routes AND NOT i.in_routes AND i.revision=e.revision
          AND e.source_id='trade_jp_estat' AND i.source_id IN ('trade_eurostat_comext','trade_us_census')
        GROUP BY ALL
    """).fetchall()
    expected = {(m, p): (value, revision) for m, p, value, revision, _, _ in cases}
    if len(expected) != len(cases) or any(total != 0 or not 1 <= n <= 6 for *_, n, total in cases):
        raise ValueError("Missing or conflicting Japanese export detail")
    observed = {}
    for partner in sorted({p for _, p in expected}):
        rows = corridor_detail(db, "hs6='854232' AND month<'2017-01'", [], ["JP"], [partner], "JP", partner)
        for row in rows:
            if row["origin"] != "JP" or row["zero_side"] != "export":
                continue
            if row["value_usd"] != 0 or row["exporter_evidence"]["source_id"] != "trade_jp_estat":
                raise ValueError("Exporter zero lost in corridor")
            observed[row["month"], partner] = row["importer_usd"], row["revision"]
    if expected != observed:
        raise ValueError("Missing importer evidence")
    return dict(cases=len(cases), partners=len({p for _, p in expected}),
                explicit_zeros=sum(n for *_, n, _ in cases), absent_fields=sum(6-n for *_, n, _ in cases))


def check_extension(folder, report):
    expected = {f"{kind}_JP_{month}.parquet" for month in MONTHS for kind in ("panel", "detail")}
    if set(report["files"]) != expected | {"coverage.json", "rates.parquet"}:
        raise ValueError("Incomplete or unexpected extension inventory")
    for name, checksum in report["files"].items():
        if digest(folder / name) != checksum:
            raise ValueError("Extension digest mismatch")
    return expected


# Rehearsal 53128646275 compared all 2,446 affected declarations with live API values.
# Require the actual production Parquet to match the rehearsal at full precision too.
EU_DIGEST = "daaeab2ee5bf0797dce153d968df38861137c36aa64be9dbc74a30c0292aba89"


def verify_eu(base):
    version = (base / "history/active.txt").read_text().strip()
    if version not in (EU, LIVE_EU):
        raise ValueError("Unknown EU history")
    if fingerprint(controls(base)) != EU_DIGEST:
        raise ValueError("EU-Japan declarations differ at full precision")
    return version


def stage(base, extension, target):
    old = active_national(base)
    report = json.loads((extension.parent / "rehearsal.json").read_text())
    version = verify_eu(base)
    if old.name != BASE or report["base"] != BASE or report["history"] != EU:
        raise ValueError("Incompatible history vintages")
    files = check_extension(extension, report)
    original = json.loads((old / "manifest.json").read_text())
    extra = json.loads((extension / "coverage.json").read_text())
    if set(extra) != {"JP_" + m.replace("-", "") for m in MONTHS} or original.keys() & extra.keys():
        raise ValueError("Unexpected month overlap")
    target.mkdir()
    history = target / "history"
    history.mkdir()
    shutil.copy2(base / "history/active.txt", history)
    shutil.copytree(base / "history" / version, history / version)
    national = target / "national" / VINTAGE
    national.mkdir(parents=True)
    for path in old.glob("*.parquet"):
        if path.name.startswith(("panel_", "detail_")):
            if path.name in files:
                raise ValueError("Refusing to overwrite national shard")
            shutil.copy2(path, national)
    for name in files:
        shutil.copy2(extension / name, national)
    (national / "manifest.json").write_text(json.dumps(original | extra, sort_keys=True))
    (national.parent / "active.txt").write_text(VINTAGE)
    prepare_history(target)
    with duckdb.connect(config={"threads": 2, "memory_limit": "512MB"}) as db:
        db.read_parquet(str(history / "prepared/resolved.parquet")).create_view("keyed")
        db.read_parquet([str(national / n) for n in files if n.startswith("detail_")]).create_view("children")
        result = verify_conflicts(db)
        if result["cases"] != 325:
            raise ValueError("Unexpected disputed corridor count")
        print("Early Japanese controls", result, flush=True)
    return result


def smoke(target, *, combined=False):
    from memory_intel.api.app import create_app
    app = create_app(repo_root=Path(__file__).resolve().parents[1], data_dir=target,
                     backups_dir=target.parent / "temporary-backups")
    with TestClient(app) as client:
        corridor = client.get("/api/overview/history?corridor=JPN-USA&hs6=854232").raise_for_status().json()
        mix = client.get("/api/industry/mix").raise_for_status().json()
        for rows in (corridor["memory_detail"], mix["rows"]):
            early = [r for r in rows if r["month"] < "2017-01" and r.get("source", r.get("source_id")) == "trade_jp_estat"]
            if {r["month"] for r in early} != set(MONTHS) or not {"Flash", "DRAM"} <= {r["label"] for r in early}:
                raise ValueError("Incomplete historical detail in API")
        if mix["national_vintage"] != VINTAGE:
            raise ValueError("Wrong API vintage")
        if combined:
            from scripts.stage_cn8 import months
            from scripts.stage_xx import DATES
            eu = [r for r in mix["rows"] if r["source"] == "trade_eurostat_comext"]
            residual = [r for r in eu if r["label"] == "Unallocated (XX)"]
            if ({r["month"] for r in eu} != set(months(2010, 2026)[:-2])
                    or {r["month"] for r in residual} != set(DATES) or len(residual) != 58
                    or round(sum(r["usd"] for r in residual), 2) != 585024.87):
                raise ValueError("Combined dashboard lost EU coverage")
            print("Combined mix verified for 202 EU months including 58 XX totals")
        print("Verified JPN-USA and industry subtype coverage across 120 months")


if __name__ == "__main__":
    base, extension, target = map(Path, sys.argv[1:])
    result = stage(base, extension, target)
    smoke(target)
    print(json.dumps(result))
