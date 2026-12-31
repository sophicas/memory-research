"""Build and audit a public-source data overlay on a clean Actions runner."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import time

import httpx
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from memory_intel.ingestion.japan_trade import trade_tables, monthly_plan

SOURCES = {"JP": "trade_jp_estat", "US": "trade_us_census"}


def months(end):
    if not re.fullmatch(r"202[2-6]-(0[1-9]|1[0-2])", end):
        raise ValueError("Unsupported publication month")
    return [f"{y}-{m:02}" for y in range(2022, 2027) for m in range(1, 13)
            if f"{y}-{m:02}" <= end]


def bootstrap(root, periods):
    folder = root / "estat_metadata"
    folder.mkdir(parents=True, exist_ok=True)
    seen = set()
    for month in periods:
        for table in trade_tables(int(month[:4])):
            if table in seen:
                continue
            print("e-Stat metadata", table, flush=True)
            response = httpx.get("https://api.e-stat.go.jp/rest/3.0/app/json/getMetaInfo",
                                 params={"appId": os.environ["JAPAN_ESTAT_APP_ID"],
                                         "statsDataId": table, "lang": "J"}, timeout=120)
            response.raise_for_status()
            info = response.json()["GET_META_INFO"]["METADATA_INF"]
            meta = {"GET_META_INFO": {"METADATA_INF": info}}
            monthly_plan(meta, table, month, "854232")
            (folder / (table + ".json")).write_text(json.dumps(meta), encoding="utf8")
            seen.add(table)


def audit(folder, periods):
    report = json.loads((folder / "manifest.json").read_text())
    for rep, source in SOURCES.items():
        total = 0
        for month in periods:
            stats = report[rep + "_" + month.replace("-", "")]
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
                    total += len(flows)
        print(rep, len(periods), "months", total, "bilateral rows", flush=True)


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
    parser.add_argument("--end", required=True)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    periods = months(args.end)
    if not args.smoke and args.end < "2026-10":
        raise ValueError("Cannot shorten the published series")
    if args.smoke:
        periods = periods[-1:]
    root = Path("data")
    vintage = "v" + time.strftime("%Y%m%d_%H%M%S", time.gmtime())
    staged = list((root / "national").glob("v*"))
    if staged:
        folder, = staged
        vintage = folder.name
    folder = root / "national" / vintage
    ready = False
    try:
        bootstrap(root, periods)
        for year in sorted({m[:4] for m in periods}):
            span = [m for m in periods if m.startswith(year)]
            run("refresh_national", "--start", span[0], "--end", span[-1],
                "--allow-live", "--vintage", vintage)
        audit(folder, periods)
        if args.smoke:
            return
        run("cli", "refresh-context", "--allow-live")
        run("refresh_policy", "--allow-live")
        run("refresh_disclosures")
        disclosures = json.loads((root / "disclosures/active.json").read_text())
        if not disclosures["records"]:
            raise ValueError("No disclosures")
        print("Phison available", any(r.get("company_id") == "TW:8299" for r in disclosures["records"]))
        context = root / "context"
        version = (context / "active.txt").read_text().strip()
        metrics = json.loads((context / (version + ".json")).read_text(encoding="utf8"))["financials"]
        names = {r["company"].lower() for r in metrics + disclosures["records"]
                 if r.get("value") is not None and "/" not in r["company"]}
        for company in ("Kioxia", "Samsung", "SK hynix", "Micron", "Western Digital", "Sandisk"):
            if not any(company.lower() in name for name in names):
                print("Missing company", company, flush=True)
                raise ValueError("Missing financial coverage")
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
