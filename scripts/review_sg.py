"""Read-only SingStat trade diagnostics. Keep values in memory, output coverage only."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

import httpx

from scripts.action_data import PRODUCTS, PROXIES, months
from scripts.watch_publications import fetch
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.national import historical_fx, resolve_partner
from memory_intel.orchestration.wave1 import parse_singstat_period, period_to_singstat_time_filter


def sample(adapter, get, month, hs, max_pages=8):
    cursor = None
    seen = set()
    rows, digests = [], []
    for page in range(max_pages):
        request = adapter.build_request(resource_id="T010001", time_filter=period_to_singstat_time_filter(month),
                                        search_hs6=hs, cursor=cursor)
        raw = get(*request)
        data = json.loads(raw.decode("utf-8-sig"))["Data"]
        parsed = adapter.parse(raw)
        matches = [r for r in parsed if r["product_code_native"].startswith(hs)]
        print(month, hs, page + 1, len(raw), len(parsed), len(matches),
              Counter(r["trade_type_native"] for r in matches), flush=True)
        if len(parsed) != len(data["rows"]) or len(matches) != len(parsed) or not matches:
            raise ValueError("Empty or unfiltered SingStat response")
        if any(parse_singstat_period(r["period_native"]) != month or r["currency"] != "SGD"
               or r["unit_measurement"].lower() not in ("thousand dollars", "thousand sgd") for r in matches):
            raise ValueError("Unexpected SingStat month or units")
        rows.extend(matches)
        digests.append(hashlib.sha256(raw).hexdigest())
        if data.get("isMore") is False:
            return rows, digests
        cursor = data.get("nextCursor")
        if data.get("isMore") is not True or not cursor or cursor in seen:
            raise ValueError("Invalid SingStat continuation")
        seen.add(cursor)
    raise ValueError("SingStat page limit")


def summarize(rows):
    kinds = Counter()
    unmatched = set()
    unique = set()
    for r in rows:
        partner = r["partner_name_native"]
        code = r["product_code_native"]
        flow = r["trade_type_native"]
        key = partner, code, flow
        if key in unique:
            raise ValueError("Duplicate SingStat product, partner and flow")
        unique.add(key)
        geo = resolve_partner(dict(reporter="SG", partner_name=partner, partner_native=partner))
        if not geo:
            unmatched.add(partner)
        category = "world" if partner.upper() == "WORLD" else "bilateral" if geo else "other"
        state = "missing" if r["value"] is None else "reported"
        kinds[f"{flow}/HS{len(code)}/{category}/{state}"] += 1
    return dict(counts=dict(kinds), unmatched=sorted(unmatched))


def main(month, product):
    months(month, month)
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
        rates = historical_fx(registry, get, month, month, {"SGD"})
        if (month, "SGD") not in rates:
            raise ValueError("Missing SGD exchange rate")
        for hs in PRODUCTS + PROXIES if product == "all" else [product]:
            try:
                rows, digests = sample(adapter, get, month, hs)
            except (KeyError, ValueError):
                # Test alternate documented search formats on a single page, never
                # accept a diagnostic page as a complete product.
                url, params, headers = adapter.build_request(
                    time_filter=period_to_singstat_time_filter(month), limit=100)
                for term in (hs, hs[:4] + " " + hs[4:], hs[:4], "MEMORIES"):
                    body = get(url, dict(params, search=term, searchoption="contains"), headers)
                    matches = adapter.parse(body, hs_prefixes=(hs,))
                    print("diagnostic", term, len(matches),
                          Counter(r["trade_type_native"] for r in matches), flush=True)
                raise
            report = dict(month=month, hs6=hs, sha256=digests, **summarize(rows))
            Path(f"sg-review-{hs}.json").write_text(json.dumps(report, indent=2), encoding="utf8")


if __name__ == "__main__":
    main(*sys.argv[1:])
