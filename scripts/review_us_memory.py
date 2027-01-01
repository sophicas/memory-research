"""Read-only US HS6 controls for historical Schedule B zero declarations."""
import hashlib
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx

from scripts.action_data import SOURCES, months
from scripts.watch_publications import fetch
from memory_intel.ingestion.base import check_global_gate
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.national import resolve_partner

FIELDS = ("E_COMMODITY", "CTY_CODE", "CTY_NAME", "ALL_VAL_MO", "ALL_VAL_YR")


def amount(value):
    if value in (None, ""):
        return None
    if not re.fullmatch(r"[0-9]+", str(value)):
        raise ValueError("Unexpected Census amount")
    return int(value)


def controls(raw, month, previous):
    """Use adjacent YTD fields only for the same country code within a year."""
    if not raw:
        raise ValueError("No national response")
    header, *body = json.loads(raw)
    if not body or not {*FIELDS, "time"} <= set(header):
        raise ValueError(f"Incomplete Census response ({len(body)} rows, missing {set((*FIELDS, 'time')) - set(header)})")
    seen = set()
    rows = []
    for cells in body:
        r = dict(zip(header, cells, strict=True))
        # The API may echo the commodity predicate after the requested fields.
        if any(r[name] != cell for name, cell in zip(header, cells, strict=True)):
            raise ValueError("Conflicting Census fields")
        if r["E_COMMODITY"] != "854232" or r["time"] != month:
            raise ValueError("Unexpected Census dimensions")
        code = r["CTY_CODE"]
        if not code or code in seen:
            raise ValueError("Missing or duplicate Census country")
        seen.add(code)
        partner = resolve_partner(dict(reporter="US", source_id=SOURCES["US"],
                                       partner_native=code, partner_name=r["CTY_NAME"]))
        monthly, ytd = amount(r["ALL_VAL_MO"]), amount(r["ALL_VAL_YR"])
        prior = 0 if month.endswith("-01") else previous.get((code, partner))
        delta = None if prior is None or ytd is None else ytd - prior
        rows.append(dict(month=month, code=code, destination=partner, monthly=monthly,
                         ytd=ytd, delta=delta))
    return rows


def window(year, start):
    if year not in {str(y) for y in range(2013, 2022)} or not re.fullmatch(r"0[1-9]|1[0-2]", start):
        raise ValueError("Invalid review window")
    # Include the previous month as a YTD baseline when resuming midyear.
    periods = months(f"{year}-12", f"{year}-{max(1, int(start) - 1):02}")
    return [(period, period >= f"{year}-{start}") for period in periods]


def main():
    periods = window(*sys.argv[1:])
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if registry.get_source_config(SOURCES["US"]).is_blocked:
        raise RuntimeError("Census source disabled")
    adapter = registry.create_adapter(SOURCES["US"])
    previous = {}
    with httpx.Client(timeout=90) as client:
        for month, publish in periods:
            print(month, flush=True)
            request = adapter.build_request(flow="exports", hs_code="854232",
                                            time_period=month, get_fields=FIELDS)
            raw = fetch(client, *request)
            rows = controls(raw, month, previous)
            previous = {(r["code"], r["destination"]): r["ytd"] for r in rows}
            if not publish:
                continue
            report = dict(rows=rows, fields=FIELDS, sha256=hashlib.sha256(raw).hexdigest(),
                          retrieved=datetime.now(UTC).isoformat())
            Path(f"us-control-{month}.json").write_text(json.dumps(report), encoding="utf8")


if __name__ == "__main__":
    main()
