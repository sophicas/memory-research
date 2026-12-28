from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from memory_intel.orchestration.asia import _normalise, load_asia, query_asia


def test_normalise_excludes_world_and_keeps_bilateral_metadata() -> None:
    item = {
        "flowCode": "X", "partnerCode": 392, "partnerISO": "JPN", "primaryValue": 1200,
        "netWgt": 60, "isNetWgtEstimated": False, "classificationCode": "H6",
        "qty": 10, "qtyUnitAbbr": "u", "isReported": True, "isAggregate": False,
    }
    row = _normalise(item, reporter="KR", hs6="854232", period="202512", iso3_to_2={"JPN": "JP"})
    assert row is not None
    assert row["partner"] == "JP" and row["flow"] == "export" and row["revision"] == "HS2022"
    world = {**item, "partnerCode": 0, "partnerISO": "W00"}
    assert _normalise(world, reporter="KR", hs6="854232", period="202512", iso3_to_2={"JPN": "JP"}) is None


def test_load_and_query_contract(tmp_path: Path) -> None:
    root = tmp_path / "data"
    folder = root / "asia" / "v20261228_230000"
    folder.mkdir(parents=True)
    frame = pd.DataFrame([
        {"month": "2025-12", "reporter": "KR", "partner": "JP", "hs6": "854232", "flow": "export", "revision": "HS2022", "usd": 100.0, "kg": 10.0, "kg_estimated": False},
        {"month": "2024-12", "reporter": "KR", "partner": "JP", "hs6": "854232", "flow": "export", "revision": "HS2022", "usd": 80.0, "kg": 8.0, "kg_estimated": False},
    ])
    frame.to_parquet(folder / "trade.parquet", index=False)
    (folder / "manifest.json").write_text(json.dumps({"data_label": "REAL_PARTIAL", "is_synthetic": False, "coverage": [], "availability": []}), encoding="utf8")
    (root / "asia" / "active.txt").write_text("v20261228_230000\n", encoding="ascii")
    loaded = load_asia(root)
    result = query_asia(root, "KR", "854232", "export", "JP")
    assert loaded["vintage"] == "v20261228_230000"
    assert result["series"][0][-1] == 10.0
    assert result["partners"] == [("JP", 100.0, 80.0)]
