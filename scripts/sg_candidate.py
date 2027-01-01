"""Private T010001 research candidate. Never create an active pointer."""
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from scripts.review_sg import sample, summarize, window
from scripts.watch_publications import fetch
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.national import historical_fx, resolve_partner
from memory_intel.orchestration.singstat_audit import component_checks, metadata, needs_review
from memory_intel.orchestration.wave1 import SINGSTAT_REGIONS, SINGSTAT_RESIDUALS, parse_singstat_period

FLOWS = {"MERCHANDISE IMPORTS": ("import", "unspecified"),
         "DOMESTIC EXPORTS": ("export", "direct_only"),
         "RE-EXPORTS": ("export", "re_export_only"),
         "MERCHANDISE EXPORTS": ("export", "includes_re_export")}


def split(rows, month, fx):
    """Preserve every cell. Keep subtotals and unresolved markets outside route inputs."""
    rate = Decimal(str(fx))
    if not rate.is_finite() or rate <= 0:
        raise ValueError("Missing same-month rate")
    gaps = []
    checks = component_checks(rows, gaps)
    summary = summarize(rows)
    evidence, panel, reexports = [], [], []
    for row in rows:
        market, code, kind = row["partner_name_native"], row["product_code_native"], row["trade_type_native"]
        if (parse_singstat_period(row["period_native"]) != month or not code.startswith("854232")
                or row["currency"] != "SGD" or row["table_id"] != "T010001"):
            raise ValueError("Source, product or period mismatch")
        flow, flag = FLOWS[kind]
        partner = resolve_partner(dict(reporter="SG", partner_name=market, partner_native=market))
        role = ("world" if market.upper() == "WORLD" else
                "residual" if market.upper() in SINGSTAT_RESIDUALS else
                "region" if market.upper() in SINGSTAT_REGIONS else
                "unassigned" if not partner or partner == "SG" else "partner")
        if role != "partner":
            partner = None
        amount = Decimal(str(row["value"])) * 1000 if row["value"] is not None else None
        evidence.append(dict(month=month, market=market, partner=partner, role=role, product=code,
                             kind=kind, native_sgd=float(amount) if amount is not None else None))
        if role != "partner" or len(code) != 6 or amount is None or flag == "includes_re_export":
            continue
        record = dict(source_id="trade_sg_singstat", reporter="SG", partner=partner, month=month,
                      hs6=code, flow=flow, re_export_flag=flag, revision="HS2022",
                      valuation="CIF" if flow == "import" else "FOB", native_currency="SGD",
                      native_value=float(amount), usd=float(amount * rate), usd_per_sgd=float(rate))
        (reexports if flag == "re_export_only" else panel).append(record)
    world = summary["inclusive_hs6_checks"]
    reasons = []
    if any(world.get(flow) != "within_one_percent" for flow in FLOWS):
        reasons.append("world")
    if summary["unmatched"]:
        reasons.append("unassigned")
    if needs_review(checks):
        reasons.append("components")
    if any(r["native_sgd"] is None for r in evidence if r["role"] == "partner"):
        reasons.append("missing")
    return dict(panel=panel, reexports=reexports, evidence=evidence), dict(
        **summary, month=month, checks=checks, discrepancies=gaps, review=reasons)


def write_candidate(output, slices, info):
    if info["classification"] != "AHTN2022":
        raise ValueError("Unexpected candidate classification")
    output.mkdir()
    periods, totals, reasons = [], Counter(), Counter()
    for month, rows, hashes, rate in slices:
        groups, diagnostic = split(rows, month, rate)
        diagnostic.update(response_sha256=hashes, usd_per_sgd=rate)
        periods.append(diagnostic)
        reasons.update(diagnostic["review"])
        for kind, records in groups.items():
            if not records:
                raise ValueError(f"Empty {kind} in {month}")
            target = output / f"{kind}_SG_{month}.parquet"
            if target.exists():
                raise ValueError("Duplicate month")
            pq.write_table(pa.Table.from_pylist(records), target, compression="zstd")
            if pq.read_table(target).to_pylist() != records:
                raise ValueError("Parquet round trip failed")
            totals[kind] += len(records)
    if not periods:
        raise ValueError("No observations")
    manifest = dict(status="research_only", audit_version=2, source="Enterprise Singapore via SingStat T010001",
                    url="https://tablebuilder.singstat.gov.sg/table/TR/T010001",
                    licence="https://data.gov.sg/open-data-licence", retrieved=datetime.now(UTC).isoformat(),
                    metadata=info, periods=periods, totals=totals, review_months=reasons)
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf8")
    return manifest


def main(start, end):
    dates = window(start, end, "854232")
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if any(registry.get_source_config(s).is_blocked for s in ("trade_sg_singstat", "fx_ecb")):
        raise PermissionError("Source disabled")
    adapter = registry.create_adapter("trade_sg_singstat")
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        def get(*args):
            return fetch(client, *args)
        info = metadata(get("https://tablebuilder.singstat.gov.sg/api/table/metadata/T010001",
                            {}, {"Accept": "application/json"}))
        if start < info["first"] or end > info["last"]:
            raise ValueError("Outside published coverage")
        rates = historical_fx(registry, get, start, end, {"SGD"})
        slices = ((m, *sample(adapter, get, m, "854232"), rates[m, "SGD"]) for m in dates)
        report = write_candidate(Path("sg-private"), slices, info)
    print("Periods", len(report["periods"]), "rows", dict(report["totals"]),
          "review months", dict(report["review_months"]))
    if report["review_months"]:
        print("Review required. Promotion blocked.")


if __name__ == "__main__":
    main(*sys.argv[1:])
