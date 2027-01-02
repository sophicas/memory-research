"""Build and audit a public-source data overlay on a clean Actions runner."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import time

import httpx
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from memory_intel.core.publication_dates import (
    default_publication_month,
    is_valid_month,
    latest_completed_month,
)
from memory_intel.ingestion.japan_trade import trade_tables, monthly_plan
from memory_intel.orchestration.asia import PRODUCTS, PROXIES
from memory_intel.orchestration.national_audit import validate_world

SOURCES = {"JP": "trade_jp_estat", "US": "trade_us_census"}


EARLIEST = {"US": "2013-01", "JP": "2017-01"}


def months(end, start="2022-01", *, now=None):
    for date in (start, end):
        if not is_valid_month(date):
            raise ValueError("Invalid month")
    if not "2013-01" <= start <= end <= latest_completed_month(now):
        raise ValueError("Unsupported publication range")
    return [f"{y}-{m:02}" for y in range(int(start[:4]), int(end[:4])+1)
            for m in range(1, 13) if start <= f"{y}-{m:02}" <= end]


def windows(start, end, smoke=False, jp_end=None, *, now=None):
    plan = {}
    for rep, first in EARLIEST.items():
        last = jp_end if rep == "JP" and jp_end is not None else end
        months(last, start, now=now)
        if first <= last:
            plan[rep] = months(last, last if smoke else max(start, first), now=now)
    return plan


def validate_resume(folder, plan):
    manifest = folder / "manifest.json"
    if not manifest.exists():
        return
    expected = {rep + "_" + month.replace("-", "")
                for rep, dates in plan.items() for month in dates}
    if set(json.loads(manifest.read_text())) - expected:
        raise ValueError("Checkpoint extends outside requested windows")


def japan_probes(start, end, *, now=None):
    """Probe the last selected month in each available e-Stat table pair."""
    selected = {}
    for month in months(end, start, now=now):
        if month >= EARLIEST["JP"]:
            selected[trade_tables(int(month[:4]))] = month
    if not selected:
        raise ValueError("No e-Stat tables in requested range")
    return {"JP": list(selected.values())}


def split_verified_jp_months(periods):
    """Partition requested JP months into (verified, unverified) by e-Stat table mapping."""
    verified, unverified = [], []
    for month in periods:
        try:
            trade_tables(int(month[:4]))
        except ValueError:
            unverified.append(month)
        else:
            verified.append(month)
    return verified, unverified


def bootstrap(root, periods, jp_all_products=False):
    tables = []
    seen = set()
    for month in periods:
        for table in trade_tables(int(month[:4])):
            if table not in seen:
                tables.append((table, month))
                seen.add(table)
    folder = root / "estat_metadata"
    folder.mkdir(parents=True, exist_ok=True)
    for table, month in tables:
        print("e-Stat metadata", table, flush=True)
        response = httpx.get("https://api.e-stat.go.jp/rest/3.0/app/json/getMetaInfo",
                             params={"appId": os.environ["JAPAN_ESTAT_APP_ID"],
                                     "statsDataId": table, "lang": "J"}, timeout=120)
        response.raise_for_status()
        info = response.json()["GET_META_INFO"]["METADATA_INF"]
        meta = {"GET_META_INFO": {"METADATA_INF": info}}
        monthly_plan(meta, table, month, PRODUCTS + PROXIES if jp_all_products else "854232")
        (folder / (table + ".json")).write_text(json.dumps(meta), encoding="utf8")


def audit(folder, periods, jp_all_products=False, *, jp_memory_only=()):
    report = json.loads((folder / "manifest.json").read_text())
    plan = periods if isinstance(periods, dict) else dict.fromkeys(SOURCES, periods)
    validate_resume(folder, plan)
    for rep, dates in plan.items():
        source = SOURCES[rep]
        total = 0
        verification = {}
        for month in dates:
            stats = report[rep + "_" + month.replace("-", "")]
            if rep == "JP":
                from memory_intel.orchestration.jp_trade import release_status
                if release_status(month) and stats.get("publication") != release_status(month):
                    raise ValueError(f"Missing or inconsistent Japanese publication status for {month}")
            panel = (pq.read_table(folder / f"panel_{rep}_{month}.parquet",
                                   columns=["month", "reporter", "source_id", "flow", "hs6",
                                            "valuation", "native_currency", "native_value"]).to_pylist()
                     if "world_checks" in stats else None)
            outcome = validate_world(stats, panel)
            verification[outcome] = verification.get(outcome, 0) + 1
            for kind in ("panel", "detail"):
                path = folder / f"{kind}_{rep}_{month}.parquet"
                rows = pq.read_table(path, columns=["month", "source_id", "flow", "usd"])
                if (not rows.num_rows or rows.num_rows != stats[kind]
                        or rows["month"].unique().to_pylist() != [month]
                        or rows["source_id"].unique().to_pylist() != [source]
                        or rows["usd"].null_count):
                    raise ValueError(f"Invalid {path.name}")
                if kind == "panel":
                    flows = rows["flow"].to_pylist()
                    if set(flows) != {"import", "export"} or flows.count("import") != stats["imports"]:
                        raise ValueError(f"Incomplete {path.name}")
                    if rep == "JP" and jp_all_products:
                        products = pq.read_table(path, columns=["hs6"])["hs6"].to_pylist()
                        required = PRODUCTS + PROXIES
                        if month in jp_memory_only:
                            if stats.get("products") != ["854232"]:
                                raise ValueError(f"Unexpected memory-only manifest for {month}")
                            required = ["854232"]
                        expected = {(f, h) for f in ("import", "export") for h in required}
                        if set(zip(flows, products)) != expected:
                            raise ValueError(f"Incomplete product coverage in {path.name}")
                    total += len(flows)
        print(rep, len(dates), "months", total, "bilateral rows", flush=True)
        print(rep, "World checks by month", verification, flush=True)


def verify_pair_inventory(folder, plan):
    """Audit staged shards before writing any active pointer or public overlay."""
    from memory_intel.orchestration.history_panel import HistoryPanel
    if __package__:
        from .audit_pairs import inventory
    else:
        from audit_pairs import inventory

    manifest = json.loads((folder / "manifest.json").read_text())
    expected = {folder / f"panel_{rep}_{month}.parquet" for rep, dates in plan.items() for month in dates}
    if set(folder.glob("panel_*.parquet")) != expected:
        raise ValueError("Unexpected national panel set")
    declared = sum(manifest[rep+"_"+month.replace("-", "")]["panel"]
                   for rep, dates in plan.items() for month in dates)
    economies = json.loads((ROOT / "config/geography/iso3166.json").read_text(encoding="utf8"))
    paths = sorted(map(str, expected))
    with tempfile.TemporaryDirectory() as tmp, HistoryPanel().cursor(paths, "declarations") as db:
        result = inventory(db, Path(tmp), economies, PRODUCTS + PROXIES)
    if result["unmapped"] or result["reported"] != declared:
        raise ValueError("National declarations lost during pair inventory")
    print("Pair inventory", result["reported"], "declarations", result["same_revision_matches"],
          "same-revision matches", result["review_counts"].get("same_revision", 0),
          "above review threshold", flush=True)
    return result


def archive(root, folder, target, ready):
    with tarfile.open(target, "w:gz") as tar:
        for path in folder.iterdir():
            if path.is_file() and (path.name in {"manifest.json", "fx_rates.parquet"} or
                    re.fullmatch(r"(panel|detail)_(JP|US)_\d{4}-\d{2}\.parquet", path.name)):
                tar.add(path, arcname=path.relative_to(root), recursive=False)
        if ready:
            for name in ("national/active.txt", "disclosures/active.json"):
                tar.add(root / name, arcname=name)
            for name in ("context", "policy"):
                pointer = root / name / "active.txt"
                version = pointer.read_text().strip().removesuffix(".json")
                if not re.fullmatch(r"[vp][0-9a-f_]+", version):
                    raise ValueError("Invalid active pointer")
                tar.add(pointer, arcname=pointer.relative_to(root))
                tar.add(pointer.parent / (version + ".json"), arcname=f"{name}/{version}.json")


def run(script, *args):
    print(script, *args[:2], flush=True)
    for attempt in range(3):
        result = subprocess.run([sys.executable, "scripts/" + script + ".py", *args],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        if not result.returncode:
            return
        # Never publish URLs, response bodies or exception messages to public logs.
        error = result.stderr.decode(errors="replace").splitlines()
        if error:
            print(re.sub("[^a-zA-Z0-9_.]", "", error[-1].split(":")[0])[:40], flush=True)
        if attempt < 2:
            time.sleep(15)
    raise RuntimeError("Source refresh failed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2022-01")
    parser.add_argument(
        "--end",
        default=None,
        help="Optional last US month and default Japan month (YYYY-MM); defaults using each reporter's expected lag",
    )
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--policy-baseline", type=Path)
    parser.add_argument("--baseline", type=Path, help="Previously accepted national/context data root")
    parser.add_argument("--remap-partners", action="store_true")
    parser.add_argument("--jp-end", help="Japan last month; defaults to --end if set, else Japan expected lag")
    parser.add_argument("--jp-all-products", action="store_true")
    args = parser.parse_args()
    end_arg = (args.end or "").strip()
    jp_end_arg = (args.jp_end or "").strip()
    end = end_arg or default_publication_month(SOURCES["US"])
    jp_end = jp_end_arg or (end if end_arg else default_publication_month(SOURCES["JP"]))
    plan = (japan_probes(args.start, jp_end) if args.smoke and args.jp_all_products
            else windows(args.start, end, args.smoke, jp_end))
    if not args.smoke and (min(end, jp_end) < "2026-10" or args.start > "2022-01"):
        raise ValueError("Cannot shorten the published series")
    verified_jp, held_jp = split_verified_jp_months(plan.get("JP", []))
    if held_jp:
        print(
            "::warning::Holding JP months without verified e-Stat tables: "
            + ", ".join(held_jp)
            + "; isolating from US and withholding release promotion",
            flush=True,
        )
        if verified_jp:
            plan["JP"] = verified_jp
        else:
            plan.pop("JP", None)
    if held_jp and not plan:
        raise ValueError("Held JP months lack verified e-Stat tables; no verified months to run")
    root = Path("data")
    vintage = "v" + time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    staged = list((root / "national").glob("v*"))
    if staged:
        folder, = staged
        validate_resume(folder, plan)
        if not args.smoke:
            folder.rename(folder.parent / vintage)
    folder = root / "national" / vintage
    ready = False
    try:
        ordered = [rep for rep in ("US", "JP") if rep in plan] + [
            rep for rep in plan if rep not in ("US", "JP")
        ]
        for rep in ordered:
            dates = plan[rep]
            if rep == "JP":
                bootstrap(root, dates, args.jp_all_products)
            for year in sorted({m[:4] for m in dates}, reverse=True):
                span = [m for m in dates if m.startswith(year)]
                print("Checking", rep, span[0], span[-1], flush=True)
                run("refresh_national", "--start", span[0], "--end", span[-1],
                    *(["--remap-partners"] if args.remap_partners else []),
                    "--reporters", rep, "--allow-live", "--release-resume", "--vintage", vintage,
                    *(["--jp-all-products"] if rep == "JP" and args.jp_all_products else []))
        audit(folder, plan, args.jp_all_products)
        verify_pair_inventory(folder, plan)
        if args.smoke:
            return
        if held_jp:
            raise ValueError("Held JP months lack verified e-Stat tables; no release promoted")
        run("cli", "refresh-context", "--allow-live")
        from memory_intel.orchestration.policy import POLICY_SOURCES, policy_baseline
        prior_policy = args.policy_baseline or args.baseline
        run("refresh_policy", "--allow-live", *(["--baseline", str(prior_policy)] if prior_policy else []))
        timeline = policy_baseline(root)
        if {r["source"] for r in timeline["policy"]} != POLICY_SOURCES:
            raise ValueError("Missing policy sources. Supply an accepted policy baseline or retry.")
        print("Policy records", len(timeline["policy"]), "retained", timeline.get("retained", {}).get("counts", {}))
        run("refresh_disclosures", *(["--baseline", str(args.baseline)] if args.baseline else []))
        disclosures = json.loads((root / "disclosures/active.json").read_text())
        if not any(not row.get("retained") for row in disclosures["records"]):
            raise ValueError("No fresh disclosures")
        print("Phison in current response", any(r.get("company_id") == "TW:8299" and r.get("status") == "reported"
                                                for r in disclosures["coverage"]))
        context = root / "context"
        version = (context / "active.txt").read_text().strip()
        metrics = json.loads((context / (version + ".json")).read_text(encoding="utf8"))["financials"]
        names = {r["company"].lower() for r in metrics + disclosures["records"]
                 if r.get("value") is not None and "/" not in r["company"]}
        for company in ("Kioxia", "Samsung", "SK hynix", "Micron", "Western Digital", "Sandisk"):
            if not any(company.lower() in name for name in names):
                print("Missing company", company, flush=True)
                raise ValueError("Missing financial coverage")
        if args.baseline:
            from memory_intel.orchestration.revisions import check_release
            summary = check_release(args.baseline, root, root / "audit/revisions" / vintage,
                                    candidate_vintage=vintage)
            print("Disclosure changes", summary["disclosures"], flush=True)
            for kind in ("panel", "detail", "financials"):
                print("Release changes", kind, summary[kind], flush=True)
        (folder.parent / "active.txt").write_text(vintage)
        ready = True
    finally:
        if folder.exists() and not args.smoke:
            archive(root, folder, "ready.tar.gz" if ready else "checkpoint.tar.gz", ready)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit("Stopped before release: " + type(exc).__name__)
