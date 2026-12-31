"""Stage national panels outside public history. Never send credentials to logs or caches."""

import argparse
import hashlib
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pandas as pd
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.asia import _periods, PRODUCTS, PROXIES
from memory_intel.orchestration.jp_trade import japan_month
from memory_intel.orchestration.national import historical_fx, hub_month, normalize
from memory_intel.orchestration.us_trade import census_month

SOURCES = {
    "US": "trade_us_census",
    "JP": "trade_jp_estat",
    "HK": "trade_hk_csd",
    "SG": "trade_sg_singstat",
}


def build(root, start, end, reporters, get, registry):
    if not "2010-01" <= start <= end <= "2026-12":
        raise ValueError("Unsupported period")
    for m in [start, end]:
        datetime.strptime(m, "%Y-%m")
    currencies = {"JP": "JPY", "US": "USD", "HK": "HKD", "SG": "SGD"}
    rates = historical_fx(registry, get, start, end, {currencies[rep] for rep in reporters} | {"EUR"})
    folder = root / "national" / datetime.now(UTC).strftime("v%Y%m%d_%H%M%S")
    folder.mkdir(parents=True)
    pd.DataFrame([dict(month=m, currency=c, usd_per_unit=v) for (m, c), v in rates.items()]).to_parquet(
        folder / "fx_rates.parquet", index=False
    )
    coverage = {}
    for rep in reporters:
        adapter = registry.create_adapter(SOURCES[rep])
        if adapter.config.is_blocked:
            raise ValueError(f"Blocked source {rep}")
        for period in _periods(start, end):
            month = period[:4] + "-" + period[4:]
            if month < ("2013-01" if rep == "US" else "2017-01"):
                continue
            if rep in ("HK", "SG"):
                records = hub_month(adapter, get, month, PRODUCTS)
            elif rep == "JP":
                records = japan_month(root, adapter, get, month, "854232")
            else:
                records = (r for hs in PRODUCTS + PROXIES for r in census_month(adapter, get, month, hs))
            groups = normalize(records, rates)
            stats = {k: len(v) for k, v in zip(("panel", "detail", "reexports", "excluded"), groups)}
            stats["imports"] = sum(r["flow"] == "import" for r in groups[0])
            coverage[rep + "_" + period] = stats
            for name, rows in zip(("panel", "detail", "reexports", "excluded"), groups):
                if rows:
                    pd.DataFrame(rows).to_parquet(folder / f"{name}_{rep}_{month}.parquet", index=False)
            print(rep, month, stats, flush=True)
    (folder / "manifest.json").write_text(json.dumps(coverage), encoding="utf8")
    return folder


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2010-01")
    parser.add_argument("--end", default="2026-10")
    parser.add_argument("--reporters", nargs="+", choices=SOURCES, default=list(SOURCES))
    parser.add_argument(
        "--promote",
        action="store_true",
        help="Activate only when each requested reporter has imports and exports",
    )
    parser.add_argument("--allow-live", action="store_true", required=True)
    args = parser.parse_args()
    load_dotenv(ROOT / ".env", interpolate=False)
    if os.getenv("K_SERVICE"):
        raise SystemExit("Local operator only")
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    cache = ROOT / "data/raw/national" / datetime.now(UTC).strftime("%Y%m%d")
    cache.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        primed_hosts: set[str] = set()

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
            time.sleep(1)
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

        folder = build(ROOT / "data", args.start, args.end, args.reporters, get, registry)
        print("Staged", folder)
        if args.promote:
            report = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
            for rep in args.reporters:
                slices = [v for k, v in report.items() if k.startswith(rep + "_")]
                if not any(v["imports"] for v in slices) or not any(
                    v["panel"] > v["imports"] for v in slices
                ):
                    raise SystemExit(f"Missing imports or exports for {rep}. Existing pointer unchanged")
            pointer = folder / "ready"
            pointer.write_text(folder.name, encoding="ascii")
            pointer.replace(folder.parent / "active.txt")


if __name__ == "__main__":
    main()
