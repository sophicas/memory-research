"""Regression tests for A07 (hardened Hong Kong C&SD Trade-IDDS adapter)."""

from __future__ import annotations

import json

import httpx
import pytest

from memory_intel.ingestion import build_default_registry
from memory_intel.ingestion.adapters import HongKongCensusAdapter
from memory_intel.ingestion.errors import AdapterFetchError


def _make_hk_adapter(payload: object | None = None) -> HongKongCensusAdapter:
    registry = build_default_registry()
    data = payload if payload is not None else {"header": {"status": {"code": 0}, "count": {"noOfRecords": 0}}, "dataSet": []}
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=data))
    adapter = registry.create_adapter("trade_hk_csd", transport=transport, sleep=lambda _: None)
    assert isinstance(adapter, HongKongCensusAdapter)
    return adapter


def _valid_row(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "period": "202601",
        "freq": "M",
        "ttype": "2",
        "cc": "840",
        "sitc": "7764",
        "sv": "12",
        "unitEN": "HK$'000",
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    "bad_dataset",
    [None, {}, "bad", [None], ["str"]],
)
def test_a07_rejects_malformed_dataset(bad_dataset: object) -> None:
    adapter = _make_hk_adapter()
    raw = json.dumps({"header": {"status": {"code": 0}}, "dataSet": bad_dataset}).encode("utf-8")
    with pytest.raises(AdapterFetchError):
        adapter.parse(raw)


def test_a07_rejects_record_count_mismatch() -> None:
    adapter = _make_hk_adapter()
    raw = json.dumps(
        {
            "header": {"status": {"code": 0}, "count": {"noOfRecords": 2}},
            "dataSet": [_valid_row()],
        }
    ).encode("utf-8")
    with pytest.raises(AdapterFetchError, match="noOfRecords|mismatch|count"):
        adapter.parse(raw)


@pytest.mark.parametrize("status_code", [1, 2, 3, 4])
def test_a07_rejects_nonzero_header_status(status_code: int) -> None:
    adapter = _make_hk_adapter()
    raw = json.dumps(
        {
            "header": {"status": {"code": status_code, "description": "API failure"}},
            "dataSet": [],
        }
    ).encode("utf-8")
    with pytest.raises(AdapterFetchError):
        adapter.parse(raw)


@pytest.mark.parametrize("missing_field", ["period", "freq", "ttype", "cc", "sv", "unitEN"])
def test_a07_rejects_missing_required_fields(missing_field: str) -> None:
    row = _valid_row()
    row.pop(missing_field)
    adapter = _make_hk_adapter()
    raw = json.dumps(
        {
            "header": {"status": {"code": 0}, "count": {"noOfRecords": 1}},
            "dataSet": [row],
        }
    ).encode("utf-8")
    with pytest.raises(AdapterFetchError, match=missing_field):
        adapter.parse(raw)


def test_a07_preserves_true_zero_and_suppression_codes_as_none() -> None:
    rows = [
        _valid_row(figure="0", cc="840"),
        _valid_row(figure="*", cc="410"),
        _valid_row(figure="-", cc="392"),
        _valid_row(figure="N.A.", cc="156"),
    ]
    adapter = _make_hk_adapter()
    raw = json.dumps(
        {
            "header": {"status": {"code": 0}, "count": {"noOfRecords": len(rows)}},
            "dataSet": rows,
        }
    ).encode("utf-8")
    parsed = adapter.parse(raw)
    assert len(parsed) == 4
    assert parsed[0]["value"] == 0.0
    assert parsed[0]["suppression_code"] is None
    for idx in (1, 2, 3):
        assert parsed[idx]["value"] is None
        assert parsed[idx]["suppression_code"] is not None


def test_a07_valid_empty_dataset_with_count_zero() -> None:
    adapter = _make_hk_adapter()
    raw = json.dumps(
        {"header": {"status": {"code": 0}, "count": {"noOfRecords": 0}}, "dataSet": []}
    ).encode("utf-8")
    assert adapter.parse(raw) == []


@pytest.mark.parametrize(
    "ttype,expected_indicator",
    [
        ("1", "unspecified"),
        ("2", "direct_only"),
        ("3", "re_export_only"),
        ("4", "includes_re_export"),
        ("5", "aggregate_only"),
    ],
)
def test_a07_maps_ttype_to_re_export_indicator(ttype: str, expected_indicator: str) -> None:
    adapter = _make_hk_adapter()
    raw = json.dumps(
        {
            "header": {"status": {"code": 0}, "count": {"noOfRecords": 1}},
            "dataSet": [_valid_row(ttype=ttype)],
        }
    ).encode("utf-8")
    parsed = adapter.parse(raw)
    assert len(parsed) == 1
    assert parsed[0]["re_export_indicator"] == expected_indicator
