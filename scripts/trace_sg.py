"""Trace missing T010001 export cells using two search widths before parsing."""
from collections import Counter
from datetime import UTC, datetime
from functools import partial
import hashlib
import json
from pathlib import Path
import re

import httpx

from scripts.review_sg import build_default_registry, check_global_gate, fetch
from memory_intel.orchestration.wave1 import parse_singstat_period, period_to_singstat_time_filter


def raw_slice(adapter, get, month, prefix):
    """Read the native dimensions directly, including HS8 children without a parent."""
    if prefix not in ("854232", "8542"):
        raise ValueError("Unexpected product window")
    cells, hashes, cursors = {}, [], set()
    cursor = None
    for _ in range(8):
        url, params, headers = adapter.build_request(
            resource_id="T010001", time_filter=period_to_singstat_time_filter(month),
            search_hs6="854232", cursor=cursor)
        params["search"] = prefix
        raw = get(url, params, headers)
        hashes.append(hashlib.sha256(raw).hexdigest())
        data = json.loads(raw)["Data"]
        if (data["id"] != "T010001" or not isinstance(data["rows"], list)
                or data["unitMeasurement"].lower() not in ("thousand dollars", "thousand sgd")):
            raise ValueError("Unexpected SingStat table")
        for row in data["rows"]:
            if parse_singstat_period(row["period"]) != month:
                raise ValueError("Wrong month")
            child = str(row.get("hs8Products") or "").strip()
            label = child or str(row.get("hs6Products") or "")
            code = re.sub(r"\s+", "", label.partition("-")[0])
            if not code.startswith("854232"):
                continue
            if not code.isdigit() or len(code) != (8 if child else 6):
                raise ValueError("Unexpected memory code")
            key = row["market"].strip().upper(), row["tradeType"].strip().upper(), code
            if key[1] not in {"MERCHANDISE IMPORTS", "MERCHANDISE EXPORTS", "DOMESTIC EXPORTS", "RE-EXPORTS"}:
                raise ValueError("Unknown trade type")
            if key in cells:
                raise ValueError("Duplicate raw cell")
            cells[key] = row["value"]
        if data["isMore"] is False:
            return cells, hashes
        cursor = data.get("nextCursor")
        if data["isMore"] is not True or not isinstance(cursor, str) or not cursor.strip() or cursor in cursors:
            raise ValueError("Invalid continuation")
        cursors.add(cursor)
    raise ValueError("Unfinished raw search")


def trace(adapter, get, case):
    month, market, missing = case["month"], case["market"], case["missing"]
    flows = {"DOMESTIC EXPORTS", "RE-EXPORTS"}
    if missing not in flows:
        raise ValueError("Unknown export component")
    narrow, hashes = raw_slice(adapter, get, month, "854232")
    wide, wide_hashes = raw_slice(adapter, get, month, "8542")
    other, = flows - {missing}
    controls = all(narrow.get((market, flow, "854232")) is not None
                   for flow in ("MERCHANDISE EXPORTS", other))
    found = {code for name, flow, code in narrow if name == market and flow == missing}
    if not narrow or narrow != wide:
        status = "search_disagreement"
    elif not controls:
        status = "controls_absent"
    elif found:
        status = "raw_component_present"
    elif hashes != case["source_hashes"]:
        status = "absent_current_response_changed"
    else:
        status = "absent_matching_response"
    return dict(**case, status=status, current_hashes=hashes, broader_hashes=wide_hashes,
                matching_cells=len(narrow), broader_cells=len(wide), found_codes=sorted(found))


def main():
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if registry.get_source_config("trade_sg_singstat").is_blocked:
        raise PermissionError("Source disabled")
    adapter = registry.create_adapter("trade_sg_singstat")
    cases = json.loads(Path("sg-investigations.json").read_text(encoding="utf8"))
    with httpx.Client(timeout=90, follow_redirects=True) as client:
        results = [trace(adapter, partial(fetch, client), case) for case in cases]
    Path("sg-trace.json").write_text(json.dumps(dict(retrieved=datetime.now(UTC).isoformat(),
                                                     cases=results), indent=2), encoding="utf8")
    print("SG native checks", dict(Counter(r["status"] for r in results)))


if __name__ == "__main__":
    main()
