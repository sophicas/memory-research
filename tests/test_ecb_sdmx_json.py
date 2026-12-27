"""Offline unit tests for ECBFxAdapter SDMX JSON parsing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from memory_intel.ingestion.adapters.fx import ECBFxAdapter
from memory_intel.ingestion.errors import AdapterFetchError
from memory_intel.ingestion.registry import load_source_configs


def _load_ecb_adapter() -> ECBFxAdapter:
    cfgs = load_source_configs(Path("config/sources"))
    return ECBFxAdapter(cfgs["fx_ecb"])


def test_ecb_parse_sdmx_json_synthetic_records() -> None:
    payload = {
        "header": {"id": "synthetic-test", "test": True},
        "dataSets": [
            {
                "series": {
                    "0:0:0:0:0": {"observations": {"0": [1.10, 0], "1": [1.12, 0]}},
                    "0:1:0:0:0": {"observations": {"0": [1500.5, 0], "1": [None, 0]}},
                }
            }
        ],
        "structure": {
            "dimensions": {
                "series": [
                    {"id": "FREQ", "values": [{"id": "M"}]},
                    {"id": "CURRENCY", "values": [{"id": "USD"}, {"id": "KRW"}]},
                    {"id": "CURRENCY_DENOM", "values": [{"id": "EUR"}]},
                ],
                "observation": [
                    {"id": "TIME_PERIOD", "values": [{"id": "2025-10"}, {"id": "2025-11"}]}
                ],
            }
        },
    }
    adapter = _load_ecb_adapter()
    records = adapter.parse(
        json.dumps(payload).encode("utf-8"),
        content_type="application/vnd.sdmx.data+json;version=1.0.0",
    )
    assert len(records) == 4
    by_key = {(r["currency"], r["period"]): r for r in records}
    assert by_key[("USD", "2025-10")]["rate"] == pytest.approx(1.10)
    assert by_key[("USD", "2025-11")]["rate"] == pytest.approx(1.12)
    assert by_key[("KRW", "2025-10")]["rate"] == pytest.approx(1500.5)
    assert by_key[("KRW", "2025-11")]["rate"] is None
    assert all(r["quote_unit"] == "currency_per_eur" for r in records)
    assert all(r["base_currency"] == "EUR" for r in records)


def test_ecb_parse_sdmx_json_empty_datasets() -> None:
    adapter = _load_ecb_adapter()
    assert adapter.parse(b'{"dataSets": [], "structure": {}}', content_type="application/json") == []


def test_ecb_parse_sdmx_json_non_object_raises() -> None:
    adapter = _load_ecb_adapter()
    with pytest.raises(AdapterFetchError):
        adapter.parse(b'["unexpected"]', content_type="application/json")
