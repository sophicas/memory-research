"""Credential-dependent trade candidates. No automatic promotion of raw pulls."""
from datetime import UTC, datetime
from pathlib import Path

import httpx

from memory_intel.ingestion.errors import IngestionError
from memory_intel.ingestion.fetcher_service import fetch_all_pages
from memory_intel.ingestion.preflight import candidate_requests
from memory_intel.ingestion.japan_trade import trade_plans
from memory_intel.ingestion.raw_writer import RawArtifactWriter
from memory_intel.ingestion.registry import build_default_registry

KEYS = {"trade_us_census": "US_CENSUS_API_KEY", "trade_kr_customs": "DATA_GO_KR_SERVICE_KEY",
        "trade_jp_estat": "JAPAN_ESTAT_APP_ID"}


def pull_trade(month, product, env_file: Path, data_dir: Path, japan_table=None):
    from dotenv import dotenv_values
    env = dotenv_values(env_file, interpolate=False) if env_file.is_file() else {}
    requests = candidate_requests(month, product, japan_table)
    registry = build_default_registry()
    writer = RawArtifactWriter(data_dir / "raw")
    vintage = datetime.now(UTC).strftime("v%Y%m%d_%H%M%S")
    status = {}
    for source, key in KEYS.items():
        if not (env.get(key) or "").strip():
            status[source] = "missing " + key
            continue
        if not requests[source]:
            status[source] = "requires --japan-table and confirmed dimensions"
            continue
        adapter = registry.create_adapter(source, env=env)
        try:
            adapter.enforce_live_guards()
            total = 0
            plans = requests[source]
            if source == "trade_jp_estat":
                plans = trade_plans(data_dir, japan_table, month, product)
            for idx, params in enumerate(plans):
                pages, _ = fetch_all_pages(adapter, vintage, raw_writer=writer,
                    artifact_prefix=f"{source}_{product}_{idx}", **params)
                if any(p.http_status != 200 or p.is_synthetic for p in pages):
                    raise ValueError("Rejected non-200 or synthetic page")
                total += sum(len(p.records) for p in pages)
            status[source] = dict(vintage=vintage, raw_records=total)
        except (IngestionError, httpx.HTTPError, ValueError, FileNotFoundError, KeyError) as exc:
            status[source] = type(exc).__name__
    return status


def pull_trade_range(start_month, end_month, product, env_file: Path, data_dir: Path, japan_table=None):
    """Pull a bounded keyed-trade candidate panel without promoting it.

    Raw pages remain under ``data/raw`` and the returned manifest contains only
    counts and status. Credentials are loaded from the ignored env file and are
    never written to the manifest or request metadata.
    """
    from dotenv import dotenv_values
    import json
    import re

    if not (re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", start_month)
            and re.fullmatch(r"20[0-9]{2}-(0[1-9]|1[0-2])", end_month)
            and start_month <= end_month):
        raise ValueError("Expected an ordered YYYY-MM range")
    if not re.fullmatch(r"[0-9]{6}", product):
        raise ValueError("Expected a six-digit product")
    env = dotenv_values(env_file, interpolate=False) if env_file.is_file() else {}
    registry = build_default_registry()
    writer = RawArtifactWriter(data_dir / "raw")
    vintage = datetime.now(UTC).strftime("v%Y%m%d_%H%M%S")
    months = []
    year, month = map(int, start_month.split("-"))
    end_year, end_num = map(int, end_month.split("-"))
    while (year, month) <= (end_year, end_num):
        months.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year, month = year + 1, 1
    manifest = {"vintage": vintage, "start": start_month, "end": end_month,
                "product": product, "sources": {}, "is_synthetic": False}
    for source, key in KEYS.items():
        if not (env.get(key) or "").strip():
            manifest["sources"][source] = {"status": "missing_key", "months": 0, "records": 0}
            continue
        if source == "trade_jp_estat" and not (japan_table or "").strip():
            manifest["sources"][source] = {"status": "missing_table", "months": 0, "records": 0}
            continue
        adapter = registry.create_adapter(source, env=env)
        source_result = {"status": "ok", "months": 0, "records": 0}
        adapter.enforce_live_guards()
        # Validate the entire requested table range before requesting any Japan pages.
        planned = {month_key: trade_plans(data_dir, japan_table, month_key, product)
                   for month_key in months} if source == "trade_jp_estat" else {}
        for month_key in months:
            plans = planned.get(month_key) or candidate_requests(month_key, product, japan_table)[source]
            if not plans:
                raise ValueError(f"No request plan for {source} {month_key}")
            monthly_count = 0
            for idx, params in enumerate(plans):
                pages, _ = fetch_all_pages(
                    adapter, vintage, raw_writer=writer,
                    artifact_prefix=f"{source}_{product}_{month_key}_{idx}", **params,
                )
                if not pages or any(page.http_status != 200 or page.is_synthetic for page in pages):
                    raise ValueError(f"Rejected response for {source} {month_key}")
                monthly_count += sum(len(page.records) for page in pages)
            source_result["months"] += 1
            source_result["records"] += monthly_count
        manifest["sources"][source] = source_result
    out = data_dir / "raw" / "keyed" / f"{vintage}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
    return manifest
