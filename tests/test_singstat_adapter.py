"""Offline unit tests for SingaporeStatAdapter (SingStat Table Builder T010001/T010002)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from memory_intel.ingestion.adapters.trade import SingaporeStatAdapter
from memory_intel.ingestion.errors import AdapterFetchError
from memory_intel.ingestion.registry import build_default_registry, load_source_configs


def _adapter() -> SingaporeStatAdapter:
    cfgs = load_source_configs(Path("config/sources"))
    return SingaporeStatAdapter(cfgs["trade_sg_singstat"], synthetic_mode=True)


def test_singstat_registered_as_real_adapter() -> None:
    registry = build_default_registry()
    ad = registry.create_adapter("trade_sg_singstat", synthetic_mode=True)
    assert isinstance(ad, SingaporeStatAdapter)
    url, params, headers = ad.build_request(time_filter="2025 Nov", limit=100, cursor="abc")
    assert url.endswith("/T010001")
    assert params == {"timeFilter": "2025 Nov", "limit": 100, "cursor": "abc"}
    assert headers["Accept"] == "application/json"


def test_singstat_limit_validation() -> None:
    ad = _adapter()
    with pytest.raises(ValueError):
        ad.build_request(limit=5001)
    with pytest.raises(ValueError):
        ad.build_request(limit=0)


def test_singstat_parse_separates_re_exports_and_preserves_zero_vs_na() -> None:
    payload = {
        "Data": {
            "id": "T010001",
            "unitMeasurement": "Thousand Dollars",
            "isMore": True,
            "nextCursor": "cursor-2",
            "rows": [
                {
                    "hs2Products": "85 - ELECTRICAL MACHINERY",
                    "hs4Products": "8542 - ELECTRONIC ICS",
                    "hs6Products": "854232 - MEMORIES",
                    "hs8Products": "",
                    "market": "CHINA",
                    "tradeType": "DOMESTIC EXPORTS",
                    "period": "2025 Nov",
                    "value": "1,234.5",
                },
                {
                    "hs2Products": "85 - ELECTRICAL MACHINERY",
                    "hs4Products": "8542 - ELECTRONIC ICS",
                    "hs6Products": "854232 - MEMORIES",
                    "hs8Products": "",
                    "market": "CHINA",
                    "tradeType": "RE-EXPORTS",
                    "period": "2025 Nov",
                    "value": "0",
                },
                {
                    "hs2Products": "85 - ELECTRICAL MACHINERY",
                    "hs4Products": "8542 - ELECTRONIC ICS",
                    "hs6Products": "854232 - MEMORIES",
                    "hs8Products": "",
                    "market": "GERMANY",
                    "tradeType": "IMPORTS",
                    "period": "2025 Nov",
                    "value": "na",
                },
                {
                    "hs2Products": "01 - LIVE ANIMALS",
                    "hs4Products": "",
                    "hs6Products": "",
                    "hs8Products": "",
                    "market": "WORLD",
                    "tradeType": "DOMESTIC EXPORTS",
                    "period": "2025 Nov",
                    "value": "86",
                },
            ],
        },
        "DataCount": 4,
        "StatusCode": 200,
    }
    ad = _adapter()
    recs = ad.parse(json.dumps(payload).encode("utf-8"), hs_prefixes=("854232",))
    assert len(recs) == 3

    dom, reexp, imp = recs
    assert dom["product_code_native"] == "854232"
    assert dom["re_export_indicator"] is False
    assert dom["value"] == pytest.approx(1234.5)
    assert dom["currency"] == "SGD"
    assert dom["unit_measurement"] == "Thousand Dollars"
    assert dom["is_more"] is True
    assert dom["next_cursor"] == "cursor-2"

    assert reexp["re_export_indicator"] is True
    assert reexp["value"] == 0.0  # true zero preserved

    assert imp["value"] is None  # 'na' is missing, NEVER zero


def test_singstat_malformed_envelope_raises() -> None:
    ad = _adapter()
    with pytest.raises(AdapterFetchError):
        ad.parse(b'{"unexpected": true}')
