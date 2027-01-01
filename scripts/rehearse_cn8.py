"""Exercise the full extension against fresh Comext detail in a disposable runner."""
from collections import defaultdict
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from scripts.stage_cn8 import BASE, months, stage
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
    modern = build_history(root, allow_live=True, detail=True, end="2026-10")
    stage(root, Path("archives/2010/cn-private"), Path("archives/2017/cn-private"), rehearsal_base=modern)
    with TestClient(create_app(data_dir=root)) as client:
        rows = client.get("/api/industry/mix").raise_for_status().json()["rows"]
    if {r["month"] for r in rows} != set(months(2010, 2026)[:-2]):
        raise ValueError("Incomplete combined mix")
    live = httpx.get("https://memory-intel-dashboard-1072959718789.asia-southeast1.run.app/api/industry/mix",
                     timeout=90).raise_for_status().json()
    if live["cn8_vintage"] != BASE or not totals(rows) or totals(live["rows"]) != totals(rows):
        raise ValueError("2022+ monthly mix differs from production")
    print("Combined API verified through October 2026. Matching retained groups", len(totals(rows)))
