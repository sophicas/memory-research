"""Read-only SingStat trade diagnostics. Keep values in memory, output coverage only."""
from collections import Counter, defaultdict
import hashlib
import json
import re
from pathlib import Path
import sys

import httpx

from scripts.action_data import PRODUCTS, PROXIES
from scripts.watch_publications import fetch
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.national import historical_fx, resolve_partner, singstat_rows
from memory_intel.orchestration.singstat_audit import component_checks, metadata, needs_review
from memory_intel.orchestration.wave1 import SINGSTAT_REGIONS, SINGSTAT_RESIDUALS, parse_singstat_period


class NoProductRows(ValueError):
    """A completed search returned no explicit six- or eight-digit product match."""

    def __init__(self, diagnostic):
        super().__init__("Empty or unfiltered SingStat response")
        self.diagnostic = diagnostic


def sample(adapter, get, month, hs, max_pages=8):
    digests = []
    levels = Counter()
    matching_parents = 0
    period_matches = 0

    def capture(*args):
        nonlocal matching_parents, period_matches
        raw = get(*args)
        for r in json.loads(raw.decode("utf-8-sig"))["Data"].get("rows") or []:
            if not isinstance(r, dict):
                raise ValueError("Malformed SingStat row")
            level = next((n for n in (8, 6, 4, 2) if r.get(f"hs{n}Products")), 0)
            levels[level] += 1
            matching_parents += adapter._extract_hs_code(r.get("hs6Products")) == hs
            period_matches += parse_singstat_period(r.get("period")) == month
        digests.append(hashlib.sha256(raw).hexdigest())
        return raw

    rows = list(singstat_rows(adapter, capture, month, hs, max_pages, print))
    if not rows:
        raise NoProductRows(dict(sha256=digests, levels=dict(levels),
                                 matching_parents=matching_parents, period_matches=period_matches))
    if any(parse_singstat_period(r["period_native"]) != month or r["currency"] != "SGD"
           or r["unit_measurement"].lower() not in ("thousand dollars", "thousand sgd") for r in rows):
        raise ValueError("Unexpected SingStat month or units")
    return rows, digests


def summarize(rows):
    kinds = Counter()
    unmatched = set()
    regions = set()
    residuals = set()
    unique = set()
    totals = defaultdict(dict)
    extra = defaultdict(list)
    for r in rows:
        partner = r["partner_name_native"]
        code = r["product_code_native"]
        flow = r["trade_type_native"]
        key = partner, code, flow
        if key in unique:
            raise ValueError("Duplicate SingStat product, partner and flow")
        unique.add(key)
        geo = resolve_partner(dict(reporter="SG", partner_name=partner, partner_native=partner))
        if partner.upper() in SINGSTAT_RESIDUALS:
            residuals.add(partner.upper())
            geo = None
        elif partner.upper() in SINGSTAT_REGIONS:
            regions.add(partner)
            geo = None
        elif (not geo or geo == "SG") and partner.upper() != "WORLD":
            geo = None
            unmatched.add(partner)
        category = "world" if partner.upper() == "WORLD" else "bilateral" if geo else "other"
        if len(code) == 6 and category == "other" and partner.upper() not in SINGSTAT_REGIONS:
            extra[flow].append(r["value"])
        if len(code) == 6 and category != "other":
            key = "WORLD" if category == "world" else geo
            if key in totals[flow]:
                raise ValueError("Multiple SingStat names for one economy")
            totals[flow][key] = r["value"]
        state = "missing" if r["value"] is None else "reported"
        kinds[f"{flow}/HS{len(code)}/{category}/{state}"] += 1
    def compare(world, values):
        if world is None or not values or None in values:
            return "incomplete"
        return "within_one_percent" if abs(sum(values) - world) * 100 <= world else "review"

    checks, inclusive = {}, {}
    for flow, parts in totals.items():
        world = parts.pop("WORLD", None)
        checks[flow] = compare(world, list(parts.values()))
        inclusive[flow] = compare(world, [*parts.values(), *extra[flow]])
    return dict(counts=dict(kinds), unmatched=sorted(unmatched), regions=sorted(regions),
                residuals=sorted(residuals), mapped_hs6_checks=checks, inclusive_hs6_checks=inclusive)


def window(start, end, product):
    end = end or start
    if start > end or any(not re.fullmatch(r"20[0-9]{2}-(?:0[1-9]|1[0-2])", d) for d in (start, end)):
        raise ValueError("Invalid SingStat date range")
    dates = [f"{y}-{m:02}" for y in range(int(start[:4]), int(end[:4]) + 1)
             for m in range(1, 13) if start <= f"{y}-{m:02}" <= end]
    if len(dates) * (len(PRODUCTS + PROXIES) if product == "all" else 1) > 168:
        raise ValueError("Split SingStat review into shorter batches")
    return dates


def main(start, product, end=""):
    dates = window(start, end, product)
    if product not in (*PRODUCTS, *PROXIES, "all"):
        raise ValueError("Unexpected product")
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
        print("T010001 metadata", info, flush=True)
        if dates[0] < info["first"] or dates[-1] > info["last"]:
            raise ValueError("Requested period outside published metadata")
        rates = historical_fx(registry, get, start, dates[-1], {"SGD"})
        if any((month, "SGD") not in rates for month in dates):
            raise ValueError("Missing SGD exchange rate")
        failed = False
        for month in dates:
            for hs in PRODUCTS + PROXIES if product == "all" else [product]:
                path = Path(f"sg-review-{month}-{hs}.json")
                try:
                    rows, digests = sample(adapter, get, month, hs)
                except NoProductRows as exc:
                    diagnostic = dict(month=month, hs6=hs, metadata=info, status="no_matched_product",
                                      **exc.diagnostic)
                    path.write_text(json.dumps(diagnostic, indent=2), encoding="utf8")
                    failed = True
                    continue
                discrepancies = []
                components = component_checks(rows, discrepancies)
                report = dict(month=month, hs6=hs, sha256=digests, metadata=info,
                              components=components, discrepancies=discrepancies, **summarize(rows))
                failed |= needs_review(components)
                checks = report["inclusive_hs6_checks"]
                failed |= bool(report["unmatched"]) or any(checks.get(flow) != "within_one_percent" for flow in (
                    "MERCHANDISE IMPORTS", "DOMESTIC EXPORTS", "RE-EXPORTS", "MERCHANDISE EXPORTS"))
                path.write_text(json.dumps(report, indent=2), encoding="utf8")
        return int(failed)


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
