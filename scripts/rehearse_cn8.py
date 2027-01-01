"""Exercise the full extension against fresh Comext detail in a disposable runner."""
from collections import defaultdict
from functools import partial
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from scripts.stage_cn8 import months, stage
from scripts.stage_xx import BASE, stage as extend, DATES
from scripts.watch_publications import fetch
from memory_intel.api.app import create_app
from memory_intel.orchestration.history import build_history, COMEXT


def totals(rows):
    grouped = defaultdict(float)
    for r in rows:
        if r["source"] == COMEXT and r["month"] >= "2022-01":
            grouped[r["month"], r["flow"], r["label"]] += r["usd"]
    return {k: round(v, 2) for k, v in grouped.items()}


if __name__ == "__main__":
    root = Path("rehearsal").resolve()
    root.mkdir()
    modern = build_history(root, allow_live=True, detail=True, include_xx=False, end="2026-10")
    stage(root, Path("archives/2010/cn-private"), Path("archives/2017/cn-private"), rehearsal_base=modern)
    from scripts.trace_cn8 import declarations, verify_mix
    with httpx.Client(timeout=90) as client:
        parents = dict(declarations(partial(fetch, client), DATES))
    extend(root, Path("xx"), rehearsal=parents)
    with TestClient(create_app(data_dir=root)) as client:
        rows = client.get("/api/industry/mix").raise_for_status().json()["rows"]
    if {r["month"] for r in rows} != set(months(2010, 2026)[:-2]):
        raise ValueError("Incomplete combined mix")
    live = httpx.get("https://memory-intel-dashboard-1072959718789.asia-southeast1.run.app/api/industry/mix",
                     timeout=90).raise_for_status().json()
    residuals = [r for r in rows if r["label"] == "Unallocated (XX)"]
    if (live["cn8_vintage"] != BASE or len(residuals) != 58
            or round(sum(r["usd"] for r in residuals), 2) != 585024.87):
        raise ValueError("Unexpected retained version or residuals")
    verify_mix([r for r in rows if r["label"] != "Unallocated (XX)"], live["rows"])
    print("202 months verified with 58 XX monthly totals and unchanged numeric subtype values")
