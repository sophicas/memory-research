"""Stage national panels outside public history. Never send credentials to logs or caches."""

import argparse
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
import hashlib
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pandas as pd
import pyarrow.parquet as pq
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from memory_intel.core.publication_dates import (
    default_publication_month,
    is_valid_month,
    latest_completed_month,
)
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.japan_trade import trade_tables
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.asia import _periods, PRODUCTS, PROXIES
from memory_intel.orchestration.jp_trade import japan_month
from memory_intel.orchestration.national_audit import validate_world, world_totals
from memory_intel.orchestration.national import PARTNER_VERSION, active_national, historical_fx, hub_month, normalize
from memory_intel.orchestration.us_trade import census_month

SOURCES = {
    "US": "trade_us_census",
    "JP": "trade_jp_estat",
    "HK": "trade_hk_csd",
    "SG": "trade_sg_singstat",
}


def stage(root, vintage, seed_active):
    name = vintage or datetime.now(UTC).strftime("v%Y%m%d_%H%M%S")
    if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", name):
        raise ValueError("Invalid national vintage")
    folder = root / "national" / name
    active = active_national(root)
    if folder == active or folder.is_symlink():
        raise ValueError("Cannot edit active national vintage. Use a new --vintage with --seed-active")
    if not folder.exists() and seed_active:
        if not active:
            raise ValueError("No active national vintage to seed")
        temp = folder.with_name(name + ".seed-" + str(os.getpid()))
        shutil.copytree(active, temp)
        (temp / ".seed").write_text(active.name, encoding="ascii")
        temp.rename(folder)
    elif folder.exists() and seed_active:
        if (
            not active
            or not (folder / ".seed").exists()
            or (folder / ".seed").read_text() != active.name
        ):
            raise ValueError("Existing national stage was not seeded from this active vintage")
    else:
        folder.mkdir(parents=True, exist_ok=bool(vintage))
    print("National stage", name, flush=True)
    return folder


def checkpoint(path, rows):
    temp = path.with_suffix(".tmp")
    pd.DataFrame(rows).to_parquet(temp, index=False)
    temp.replace(path)


def complete_japan_panel(rows):
    expected = {(flow, hs) for flow in ("import", "export") for hs in PRODUCTS + PROXIES}
    return {(row["flow"], row["hs6"]) for row in rows} == expected


def resolve_reporter_ends(reporters, end=None, *, now=None):
    """Return final month per reporter using explicit end or each source's own default lag."""
    explicit = (end or "").strip()
    if explicit:
        return {rep: explicit for rep in dict.fromkeys(reporters)}
    return {
        rep: default_publication_month(SOURCES[rep], now=now)
        for rep in dict.fromkeys(reporters)
    }


def split_verified_jp_months(periods):
    """Partition JP months into (verified, unverified) by verified e-Stat table years."""
    verified, unverified = [], []
    for month in periods:
        try:
            trade_tables(int(month[:4]))
        except ValueError:
            unverified.append(month)
        else:
            verified.append(month)
    return verified, unverified


def build(
    root,
    start,
    end,
    reporters,
    get,
    registry,
    *,
    vintage=None,
    seed_active=False,
    max_pages=8,
    workers=3,
    release_resume=False,
    jp_all_products=False,
    remap_partners=False,
    reporter_ends=None,
    now=None,
):
    if not reporters:
        raise ValueError("Unsupported period or empty reporter set")
    unique_reporters = list(dict.fromkeys(reporters))
    if reporter_ends is not None:
        if any(rep not in reporter_ends for rep in unique_reporters):
            raise ValueError("Missing reporter end month")
        ends = {rep: reporter_ends[rep] for rep in unique_reporters}
    else:
        ends = {rep: end for rep in unique_reporters}
    latest_allowed = latest_completed_month(now)
    for rep_end in (start, *ends.values()):
        if not is_valid_month(rep_end):
            raise ValueError("Unsupported period or empty reporter set")
    if any(not "2010-01" <= start <= rep_end <= latest_allowed for rep_end in ends.values()):
        raise ValueError("Unsupported period or empty reporter set")
    if max_pages < 1 or workers not in range(1, 5):
        raise ValueError("Invalid request limits")
    folder = stage(root, vintage, seed_active)
    manifest = folder / "manifest.json"
    coverage = json.loads(manifest.read_text(encoding="utf8")) if manifest.exists() else {}
    names = ("panel", "detail", "reexports", "excluded")
    pending = []
    held_jp = []
    for rep in unique_reporters:
        rep_months = [
            period[:4] + "-" + period[4:]
            for period in _periods(start, ends[rep])
            if period[:4] + "-" + period[4:] >= ("2013-01" if rep == "US" else "2017-01")
        ]
        if rep == "JP":
            rep_months, unverified = split_verified_jp_months(rep_months)
            if unverified:
                held_jp.extend(unverified)
                print(
                    "::warning::Holding JP months without verified e-Stat tables: "
                    + ", ".join(unverified)
                    + "; continuing other requested reporters/verified months only",
                    flush=True,
                )
        for month in rep_months:
            period = month.replace("-", "")
            key = rep + "_" + period
            files = {k: folder / f"{k}_{rep}_{month}.parquet" for k in names}
            stats = coverage.get(key, {})
            # Deployment archives intentionally omit excluded rows and re-exports.
            # Local research still requires every file recorded in its manifest.
            required = ("panel", "detail") if release_resume and rep in ("US", "JP") else names
            stale = remap_partners and rep in {"US", "JP"} and stats.get("partner_version") != PARTNER_VERSION
            if not stale and stats.get("panel") and (not release_resume or stats.get("detail")) and all(
                not stats.get(k) or (path.is_file() and pq.read_metadata(path).num_rows == stats[k])
                for k, path in files.items() if k in required
            ):
                if rep != "JP" or not jp_all_products or complete_japan_panel(
                    pq.read_table(files["panel"], columns=["flow", "hs6"]).to_pylist()
                ):
                    validate_world(stats, pq.read_table(files["panel"]).to_pylist()
                                   if "world_checks" in stats else None)
                    print("Resume: verified files present", key, flush=True)
                    continue
            pending.append((rep, month, key, files))
    if not pending:
        if held_jp and not coverage:
            raise ValueError(
                "No verified Japanese commodity tables for requested months: "
                + ", ".join(held_jp)
            )
        if not coverage:
            raise ValueError("No supported reporter months")
        return folder
    currencies = {"JP": "JPY", "US": "USD", "HK": "HKD", "SG": "SGD"}
    fxfile = folder / "fx_rates.parquet"
    rates = {}
    if fxfile.exists():
        rates = {(r.month, r.currency): r.usd_per_unit for r in pd.read_parquet(fxfile).itertuples()}
    needed = {
        currencies[r] for r, m, _, _ in pending if r in ("SG", "JP") and (m, currencies[r]) not in rates
    }
    if needed:
        fx_end = max(m for r, m, _, _ in pending if r in ("SG", "JP"))
        for key, value in historical_fx(registry, get, start, fx_end, needed).items():
            rates.setdefault(key, value)
        checkpoint(
            fxfile, [dict(month=m, currency=c, usd_per_unit=v) for (m, c), v in sorted(rates.items())]
        )
    for rep, month, key, files in pending:
        adapter = registry.create_adapter(SOURCES[rep])
        if adapter.config.is_blocked:
            raise ValueError(f"Blocked source {rep}")
        print("Fetching", rep, month, flush=True)
        if rep == "HK":
            records = list(hub_month(adapter, get, month, PRODUCTS, world_only=True))
            if not records:
                raise ValueError("Empty HK World response")
            checkpoint(folder / f"world_HK_{month}.parquet", records)
            print("HK World only", month, len(records), flush=True)
            continue
        if rep == "SG":
            records = hub_month(
                adapter,
                get,
                month,
                PRODUCTS,
                max_pages=max_pages,
                progress=lambda line: print(line, flush=True),
            )
        elif rep == "JP":
            products = PRODUCTS + PROXIES if jp_all_products else ("854232",)
            records = japan_month(root, adapter, get, month, products)
        else:

            def product(hs):
                return list(census_month(adapter, get, month, hs))

            with ThreadPoolExecutor(max_workers=workers) as pool:
                records = [row for batch in pool.map(product, PRODUCTS + PROXIES) for row in batch]
        groups = normalize(records, rates)
        if rep == "JP" and jp_all_products and not complete_japan_panel(groups[0]):
            raise ValueError(f"Incomplete {key}: missing e-Stat product or direction")
        stats = {k: len(v) for k, v in zip(names, groups)}
        if rep == "JP":
            from memory_intel.orchestration.jp_trade import release_status
            if publication := release_status(month):
                stats["publication"] = publication
        stats["partner_version"] = PARTNER_VERSION
        stats["imports"] = sum(r["flow"] == "import" for r in groups[0])
        if not stats["panel"] or any(r["reason"] == "missing_fx" for r in groups[3]):
            raise ValueError(f"Incomplete {key}: empty panel or missing FX. No checkpoint written")
        if rep in {"US", "JP"}:
            stats["world_checks"] = world_totals(groups[0], groups[1], groups[3])
            validate_world(stats)
        for name, rows in zip(names, groups):
            if rows:
                checkpoint(files[name], rows)
            elif files[name].exists():
                files[name].unlink()
        coverage[key] = stats
        temp = folder / "manifest.tmp"
        temp.write_text(json.dumps(coverage, sort_keys=True), encoding="utf8")
        temp.replace(manifest)
        print("Saved", key, {k: v for k, v in stats.items() if k != "world_checks"}, flush=True)
    return folder


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jp-all-products", action="store_true",
                        help="Request all seven Japanese HS6 groups and verify both flows")
    parser.add_argument("--remap-partners", action="store_true")
    parser.add_argument("--release-resume", action="store_true", help="Verify only archived US/JP panel and detail files on resume")
    parser.add_argument("--start", default="2010-01")
    parser.add_argument(
        "--end",
        default=None,
        help="Optional final month (YYYY-MM); defaults using each requested reporter's expected lag",
    )
    parser.add_argument(
        "--reporters",
        nargs="+",
        choices=SOURCES,
        default=["US", "JP"],
        help="US/JP bilateral. HK World only, SG bounded diagnostic. Use refresh_asia for HK/SG bilateral history.",
    )
    parser.add_argument("--vintage", help="Resume a non-active vYYYYMMDD_HHMMSS")
    parser.add_argument(
        "--seed-active", action="store_true", help="Copy active months into a new stage once"
    )
    parser.add_argument("--max-pages", type=int, default=8, help="SingStat page cap per month")
    parser.add_argument("--census-workers", type=int, choices=range(1, 5), default=3)
    parser.add_argument(
        "--promote",
        action="store_true",
        help="Activate only when each requested reporter has imports and exports",
    )
    parser.add_argument("--allow-live", action="store_true", required=True)
    args = parser.parse_args()
    if args.promote and "HK" in args.reporters:
        parser.error("HK Trade-IDDS is World-only and cannot be promoted")
    load_dotenv(ROOT / ".env", interpolate=False)
    if os.getenv("K_SERVICE"):
        raise SystemExit("Local operator only")
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    cache = ROOT / "data/raw/national" / datetime.now(UTC).strftime("%Y%m%d")
    cache.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        primed_hosts: set[str] = set()
        pace = Lock()
        next_start = 0.0

        def get(url, params, headers):
            public = {k: v for k, v in params.items() if k.lower() not in ("key", "appid")}
            key = hashlib.sha256(json.dumps([url, public], sort_keys=True).encode()).hexdigest()
            path = cache / key
            digest = cache / (key + ".sha256")
            if path.exists() and digest.exists():
                raw = path.read_bytes()
                if digest.read_text() != hashlib.sha256(raw).hexdigest():
                    raise ValueError("Cache integrity failure")
                return raw
            if "tradeidds.censtatd.gov.hk" in url and "tradeidds.censtatd.gov.hk" not in primed_hosts:
                client.get("https://tradeidds.censtatd.gov.hk/")
                primed_hosts.add("tradeidds.censtatd.gov.hk")
            nonlocal next_start
            with pace:
                time.sleep(max(0, next_start - time.monotonic()))
                next_start = time.monotonic() + (
                    0.35 if url.startswith("https://api.census.gov/") else 1
                )
            try:
                response = client.get(url, params=params, headers=headers)
            except httpx.HTTPError:
                raise RuntimeError(f"Request failed at {url}") from None
            if response.status_code == 204:
                return b""
            if response.status_code != 200:
                raise RuntimeError(f"HTTP {response.status_code} at {url}")
            raw = response.content
            if any(str(v).encode() in raw for k, v in params.items() if k not in public and v):
                raise ValueError("Credential echoed in response")
            path.write_bytes(raw)
            digest.write_text(hashlib.sha256(raw).hexdigest())
            return raw

        ends = resolve_reporter_ends(args.reporters, args.end)
        held_jp = []
        if "JP" in ends and max(args.start, "2017-01") <= ends["JP"]:
            jp_months = [
                p[:4] + "-" + p[4:]
                for p in _periods(max(args.start, "2017-01"), ends["JP"])
            ]
            _, held_jp = split_verified_jp_months(jp_months)
        folder = build(
            ROOT / "data",
            args.start,
            max(ends.values()),
            args.reporters,
            get,
            registry,
            vintage=args.vintage,
            seed_active=args.seed_active,
            max_pages=args.max_pages,
            workers=args.census_workers,
            release_resume=args.release_resume,
            remap_partners=args.remap_partners,
            jp_all_products=args.jp_all_products,
            reporter_ends=ends,
        )
        print("Staged", folder)
        if args.promote:
            if held_jp:
                raise SystemExit(
                    "Held JP months lack verified e-Stat tables ("
                    + ", ".join(held_jp)
                    + "). Existing pointer unchanged"
                )
            report = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
            for rep in args.reporters:
                slices = [v for k, v in report.items() if k.startswith(rep + "_")]
                if not any(v["imports"] for v in slices) or not any(
                    v["panel"] > v["imports"] for v in slices
                ):
                    raise SystemExit(f"Missing imports or exports for {rep}. Existing pointer unchanged")
            for stats in report.values():
                validate_world(stats)
            pointer = folder / "ready"
            pointer.write_text(folder.name, encoding="ascii")
            pointer.replace(folder.parent / "active.txt")


if __name__ == "__main__":
    main()
