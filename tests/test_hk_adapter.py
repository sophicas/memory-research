"""Offline tests for the Hong Kong Trade-IDDS adapter."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from memory_intel.ingestion.adapters.trade import HongKongCensusAdapter

ROOT = Path(__file__).resolve().parents[1]


def _adapter() -> HongKongCensusAdapter:
    from memory_intel.ingestion.registry import load_source_configs
    cfg = load_source_configs(ROOT / "config/sources")
    return HongKongCensusAdapter(cfg["trade_hk_csd"], synthetic_mode=True)


def test_build_request_keeps_trade_type_and_hkhs6() -> None:
    ad = _adapter()
    url, params, _ = ad.build_request(
        period_start="201805", period_end="201806", trade_type=3, code="854232", partner="CN", partner_class="C"
    )
    assert url.endswith("/api/get")
    assert params["ttype"] == "3"
    assert params["codeclass"] == "HKHS6"
    assert params["code"] == "854232"
    assert params["ccclass"] == "C"
    assert params["cc"] == "CN"


def test_build_request_rejects_invalid_frequency_and_period() -> None:
    ad = _adapter()
    with pytest.raises(ValueError, match="frequency"):
        ad.build_request(period_start="2018", period_end="2019", trade_type=2, frequency="Q")
    with pytest.raises(ValueError, match="YYYYMM"):
        ad.build_request(period_start="2018", period_end="201901", trade_type=2)


def test_parse_separates_domestic_exports_and_reexports_and_preserves_scale() -> None:
    ad = _adapter()
    payload = {
        "header": {"status": {"code": 0, "description": "Query success"}},
        "dataSet": [
            {"freq": "M", "period": "201805", "ttype": 2, "ttypeDescEN": "Domestic exports", "cc": "CN", "ccDescEN": "CHINESE MAINLAND", "sv": "VCm", "svDescEN": "Value (Monthly)", "unitEN": "HK$'000", "figure": "12"},
            {"freq": "M", "period": "201805", "ttype": 3, "ttypeDescEN": "Re-exports", "cc": "CN", "ccDescEN": "CHINESE MAINLAND", "sv": "VCm", "svDescEN": "Value (Monthly)", "unitEN": "HK$'000", "figure": "34"},
        ],
    }
    rows = ad.parse(json.dumps(payload).encode())
    assert [row["trade_type_native"] for row in rows] == [2, 3]
    assert [row["re_export_indicator"] for row in rows] == [False, True]
    assert rows[0]["currency"] == "HKD"
    assert rows[0]["value"] == 12.0
    assert rows[0]["value_scale"] == 1000
