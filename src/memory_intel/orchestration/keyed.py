"""Credential-dependent trade candidates. No automatic promotion of raw pulls."""
from pathlib import Path
from datetime import datetime, timezone

import httpx

from memory_intel.ingestion.errors import IngestionError
from memory_intel.ingestion.fetcher_service import fetch_all_pages
from memory_intel.ingestion.preflight import candidate_requests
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
    vintage = datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S")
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
            for idx, params in enumerate(requests[source]):
                if source == "trade_jp_estat":
                    params.update(cd_time=month.replace("-", ""), cd_cat01=product)
                pages, _ = fetch_all_pages(adapter, vintage, raw_writer=writer,
                    artifact_prefix=f"{source}_{product}_{idx}", **params)
                if any(p.http_status != 200 or p.is_synthetic for p in pages):
                    raise ValueError("Rejected non-200 or synthetic page")
                total += sum(len(p.records) for p in pages)
            status[source] = dict(vintage=vintage, raw_records=total)
        except (IngestionError, httpx.HTTPError, ValueError) as exc:
            status[source] = type(exc).__name__
    return status
