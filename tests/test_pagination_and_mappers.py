"""Regression tests for A03 (canonical source mappers), A04 (shared fetcher), and A05 (pagination)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from memory_intel.ingestion import RawArtifactWriter, build_default_registry
from memory_intel.ingestion.errors import AdapterFetchError
from memory_intel.ingestion.fetcher_service import build_source_fetcher, fetch_all_pages
from memory_intel.normalization.source_mappers import (
    map_eurostat_records,
    map_hk_records,
    map_kr_records,
    map_sg_records,
)


# ---------------------------------------------------------------------------
# A05 — Pagination metadata & loop protection
# ---------------------------------------------------------------------------


def test_a05_singapore_filtered_empty_page_still_follows_next_cursor(tmp_path: Path) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        cursor = request.url.params.get("cursor")
        calls.append(cursor or "initial")
        if cursor is None:
            # Page 1 contains only non-matching HS code; after filtering records=[]
            return httpx.Response(
                200,
                json={
                    "Data": {
                        "id": "T010001",
                        "unitMeasurement": "Thousand SGD",
                        "isMore": True,
                        "nextCursor": "cur-page-2",
                        "rows": [
                            {
                                "period": "2026 Jan",
                                "hs8Products": "99999999 - Other",
                                "tradeType": "DOMESTIC EXPORTS",
                                "market": "UNITED STATES",
                                "value": "10",
                            }
                        ],
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "Data": {
                    "id": "T010001",
                    "unitMeasurement": "Thousand SGD",
                    "isMore": False,
                    "nextCursor": None,
                    "rows": [
                        {
                            "period": "2026 Jan",
                            "hs8Products": "85423210 - Memories",
                            "tradeType": "DOMESTIC EXPORTS",
                            "market": "UNITED STATES",
                            "value": "12",
                        }
                    ],
                }
            },
        )

    registry = build_default_registry()
    adapter = registry.create_adapter(
        "trade_sg_singstat", transport=httpx.MockTransport(handler), sleep=lambda _: None
    )
    writer = RawArtifactWriter(base_dir=tmp_path / "raw")
    results, refs = fetch_all_pages(
        adapter,
        "v-sg-1",
        raw_writer=writer,
        hs_prefixes=("854232",),
        max_pages=5,
    )
    assert calls == ["initial", "cur-page-2"]
    assert len(results) == 2
    assert len(refs) == 2
    assert refs[0].data_path.name != refs[1].data_path.name
    assert "_p0001" in refs[0].data_path.name
    assert "_p0002" in refs[1].data_path.name
    assert results[0].records == []
    assert len(results[1].records) == 1


def test_a05_repeated_cursor_raises_adapter_fetch_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "Data": {
                    "id": "T010001",
                    "unitMeasurement": "Thousand SGD",
                    "isMore": True,
                    "nextCursor": "stuck-cursor",
                    "rows": [],
                }
            },
        )

    registry = build_default_registry()
    adapter = registry.create_adapter(
        "trade_sg_singstat", transport=httpx.MockTransport(handler), sleep=lambda _: None
    )
    with pytest.raises(AdapterFetchError, match="[Rr]epeated|loop|cursor"):
        fetch_all_pages(adapter, "v-sg-loop", max_pages=5)


def test_a05_japan_non_advancing_next_key_raises_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "GET_STATS_DATA": {
                    "RESULT": {"STATUS": 0},
                    "STATISTICAL_DATA": {
                        "RESULT_INF": {"NEXT_KEY": 1},
                        "DATA_INF": {"VALUE": [{"$": "100", "@time": "202601"}]},
                    },
                }
            },
        )

    registry = build_default_registry()
    adapter = registry.create_adapter(
        "trade_jp_estat",
        transport=httpx.MockTransport(handler),
        env={"JAPAN_ESTAT_APP_ID": "test-app-id"},
        sleep=lambda _: None,
    )
    with pytest.raises(AdapterFetchError, match="NEXT_KEY|position|advance"):
        fetch_all_pages(adapter, "v-jp-loop", stats_data_id="0001", max_pages=5)


# ---------------------------------------------------------------------------
# A03 — Canonical source mappers
# ---------------------------------------------------------------------------


def test_a03_hk_mapper_scales_thousand_hkd_once() -> None:
    rows = map_hk_records(
        [
            {
                "period_native": "202601",
                "frequency": "M",
                "trade_type_native": "2",
                "partner_code_native": "840",
                "partner_name_native": "USA",
                "product_code_native": "7764",
                "statistic_native": "V",
                "value": 12.0,
                "value_scale": 1000,
                "currency": "HKD",
                "value_unit": "HK$'000",
                "suppression_code": None,
            }
        ],
        vintage_id="v-hk-1",
        retrieved_at="2026-02-01T00:00:00Z",
    )
    assert len(rows) == 1
    assert rows[0]["native_currency"] == "HKD"
    assert rows[0]["native_value"] == pytest.approx(12000.0)
    assert rows[0]["value_scale_applied"] == pytest.approx(1000.0)
    assert rows[0]["re_export_indicator"] == "direct_only"


def test_a03_sg_mapper_scales_thousand_sgd_once_and_separates_reexport() -> None:
    rows = map_sg_records(
        [
            {
                "table_id": "T010001",
                "period_native": "2026 Jan",
                "product_code_native": "85423210",
                "partner_name_native": "UNITED STATES",
                "trade_type_native": "DOMESTIC EXPORTS",
                "value": 12.0,
                "unit_measurement": "Thousand SGD",
                "currency": "SGD",
            },
            {
                "table_id": "T010001",
                "period_native": "2026 Jan",
                "product_code_native": "85423210",
                "partner_name_native": "UNITED STATES",
                "trade_type_native": "RE-EXPORTS",
                "value": 5.0,
                "unit_measurement": "Thousand SGD",
                "currency": "SGD",
            },
        ],
        vintage_id="v-sg-1",
        retrieved_at="2026-02-01T00:00:00Z",
    )
    assert len(rows) == 2
    assert rows[0]["native_currency"] == "SGD"
    assert rows[0]["native_value"] == pytest.approx(12000.0)
    assert rows[0]["flow_code"] == "export"
    assert rows[0]["re_export_indicator"] == "direct_only"
    assert rows[1]["flow_code"] == "re_export"
    assert rows[1]["re_export_indicator"] == "re_export_only"
    assert rows[1]["native_value"] == pytest.approx(5000.0)


def test_a03_kr_mapper_splits_export_import_exact_usd() -> None:
    rows = map_kr_records(
        [
            {
                "period_native": "202601",
                "hs_code": "8542321000",
                "partner_code_native": "US",
                "exp_usd": 12,
                "imp_usd": 7,
            }
        ],
        vintage_id="v-kr-1",
        retrieved_at="2026-02-01T00:00:00Z",
    )
    assert len(rows) == 2
    by_flow = {r["flow_code"]: r for r in rows}
    assert by_flow["export"]["native_currency"] == "USD"
    assert by_flow["export"]["native_value"] == pytest.approx(12.0)
    assert by_flow["export"]["source_usd_value"] == pytest.approx(12.0)
    assert by_flow["export"]["value_scale_applied"] == pytest.approx(1.0)
    assert by_flow["import"]["native_value"] == pytest.approx(7.0)
    assert by_flow["import"]["source_usd_value"] == pytest.approx(7.0)


def test_a03_eurostat_mapper_keeps_quantity_in_100kg_native() -> None:
    rows = map_eurostat_records(
        [
            {
                "reporter": "DE",
                "partner": "US",
                "time": "2026-01",
                "product": "854232",
                "flow": "2",
                "indicators": "QUANTITY_IN_100KG",
                "value": 6.48,
            }
        ],
        vintage_id="v-eu-1",
        retrieved_at="2026-02-01T00:00:00Z",
    )
    assert len(rows) == 1
    assert rows[0]["quantity_1"] == pytest.approx(6.48)
    assert rows[0]["quantity_1_unit"] == "100kg"
    assert rows[0]["native_value"] is None


# ---------------------------------------------------------------------------
# A04 — Shared build_source_fetcher factory
# ---------------------------------------------------------------------------


def test_a04_build_source_fetcher_uses_shared_pagination_and_requires_vintage(tmp_path: Path) -> None:
    fetcher_missing_vid = build_source_fetcher(raw_dir=tmp_path / "raw", vintage_id=None)
    with pytest.raises(AdapterFetchError, match="vintage_id"):
        fetcher_missing_vid("trade_sg_singstat")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "Data": {
                    "id": "T010001",
                    "unitMeasurement": "Thousand SGD",
                    "isMore": False,
                    "nextCursor": None,
                    "rows": [
                        {
                            "period": "2026 Jan",
                            "hs8Products": "85423210 - Memories",
                            "tradeType": "DOMESTIC EXPORTS",
                            "market": "UNITED STATES",
                            "value": "12",
                        }
                    ],
                }
            },
        )

    fetcher = build_source_fetcher(
        raw_dir=tmp_path / "raw",
        vintage_id="v-shared-1",
        transport_map={"trade_sg_singstat": httpx.MockTransport(handler)},
        fetch_params_by_source={"trade_sg_singstat": {"hs_prefixes": ("854232",)}},
    )
    payload: dict[str, Any] = fetcher("trade_sg_singstat")
    assert payload["vintage_id"] == "v-shared-1"
    assert len(payload["observations"]) == 1
    assert payload["observations"][0]["native_value"] == pytest.approx(12000.0)
