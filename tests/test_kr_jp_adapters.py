"""Offline unit tests for KoreaCustomsAdapter (dataset 15100475) and JapanEStatAdapter (v3.0)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from memory_intel.ingestion.adapters.trade import JapanEStatAdapter, KoreaCustomsAdapter
from memory_intel.ingestion.errors import AdapterFetchError, BlockedSourceError
from memory_intel.ingestion.registry import build_default_registry, load_source_configs


def _kr_adapter(monkeypatch: pytest.MonkeyPatch, api_key: str | None = "test-key") -> KoreaCustomsAdapter:
    if api_key is None:
        monkeypatch.delenv("DATA_GO_KR_SERVICE_KEY", raising=False)
    else:
        monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", api_key)
    cfgs = load_source_configs(Path("config/sources"))
    return KoreaCustomsAdapter(cfgs["trade_kr_customs"], synthetic_mode=True)


def _jp_adapter(monkeypatch: pytest.MonkeyPatch, api_key: str | None = "test-app-id") -> JapanEStatAdapter:
    if api_key is None:
        monkeypatch.delenv("JAPAN_ESTAT_APP_ID", raising=False)
    else:
        monkeypatch.setenv("JAPAN_ESTAT_APP_ID", api_key)
    cfgs = load_source_configs(Path("config/sources"))
    return JapanEStatAdapter(cfgs["trade_jp_estat"], synthetic_mode=True)


def test_kr_customs_registered_and_validates_key_and_window(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = build_default_registry()
    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "dummy-key")
    ad = registry.create_adapter("trade_kr_customs", synthetic_mode=True)
    assert isinstance(ad, KoreaCustomsAdapter)
    url, params, _ = ad.build_request(
        strt_yymm="202501", end_yymm="202512", hs_sgmt="854232", cnty_cd="CN"
    )
    assert "1220000/nitemtrade/getNitemtradeList" in url
    assert params["hsSgn"] == "854232"
    assert params["cntyCd"] == "CN"

    # >12 months rejected
    with pytest.raises(ValueError, match="12 months"):
        ad.build_request(strt_yymm="202401", end_yymm="202501")

    # reversed window rejected
    with pytest.raises(ValueError):
        ad.build_request(strt_yymm="202512", end_yymm="202501")

    # missing key raises BlockedSourceError
    ad_nokey = _kr_adapter(monkeypatch, api_key=None)
    with pytest.raises(BlockedSourceError):
        ad_nokey.build_request(strt_yymm="202501", end_yymm="202503")


def test_kr_customs_parse_xml_exact_usd_zero_vs_missing() -> None:
    xml_bytes = b"""<?xml version="1.0" encoding="UTF-8"?>
    <response>
      <header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header>
      <body>
        <items>
          <item>
            <year>2025.11</year>
            <hsCd>8542321010</hsCd>
            <statKor>DRAM</statKor>
            <statCd>CN</statCd>
            <statCdCntnKor1>China</statCdCntnKor1>
            <expDlr>1234567</expDlr>
            <expWgt>450</expWgt>
            <impDlr>0</impDlr>
            <impWgt></impWgt>
            <balPayments>1234567</balPayments>
          </item>
        </items>
      </body>
    </response>
    """
    cfgs = load_source_configs(Path("config/sources"))
    ad = KoreaCustomsAdapter(cfgs["trade_kr_customs"], synthetic_mode=True)
    recs = ad.parse(xml_bytes)
    assert len(recs) == 1
    r = recs[0]
    assert r["value_unit"] == "exact_usd"
    assert r["exp_usd"] == pytest.approx(1234567.0)  # EXACT USD, NOT * 1000
    assert r["exp_wgt_kg"] == pytest.approx(450.0)
    assert r["imp_usd"] == 0.0  # true zero preserved
    assert r["imp_wgt_kg"] is None  # blank is missing, NEVER zero
    assert r["hs_code"] == "8542321010"


def test_kr_customs_parse_blocks_xml_entity_and_handles_error_code() -> None:
    cfgs = load_source_configs(Path("config/sources"))
    ad = KoreaCustomsAdapter(cfgs["trade_kr_customs"], synthetic_mode=True)

    xxe = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "evil">]><response>&xxe;</response>'
    with pytest.raises(AdapterFetchError):
        ad.parse(xxe)

    err_xml = (
        b"<response><header><resultCode>23</resultCode>"
        b"<resultMsg>LIMITED_NUMBER_OF_SERVICE_REQUESTS_PER_SECOND_EXCEEDS_ERROR</resultMsg>"
        b"</header></response>"
    )
    with pytest.raises(AdapterFetchError, match="23"):
        ad.parse(err_xml)


def test_jp_estat_registered_and_validates_key_and_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = build_default_registry()
    monkeypatch.setenv("JAPAN_ESTAT_APP_ID", "dummy-app-id")
    ad = registry.create_adapter("trade_jp_estat", synthetic_mode=True)
    assert isinstance(ad, JapanEStatAdapter)
    url, params, _ = ad.build_request(stats_data_id="0003410379", start_position=100001, limit=500)
    assert "api.e-stat.go.jp/rest/3.0/app/json/getStatsData" in url
    assert params["statsDataId"] == "0003410379"
    assert params["startPosition"] == 100001
    assert params["limit"] == 500

    with pytest.raises(ValueError, match="100000"):
        ad.build_request(stats_data_id="0003410379", limit=100001)

    ad_nokey = _jp_adapter(monkeypatch, api_key=None)
    with pytest.raises(BlockedSourceError):
        ad_nokey.build_request(stats_data_id="0003410379")


def test_jp_estat_parse_json_with_next_key_and_suppressed_values() -> None:
    payload = {
        "GET_STATS_DATA": {
            "RESULT": {"STATUS": 0, "ERROR_MSG": "OK"},
            "STATISTICAL_DATA": {
                "RESULT_INF": {"TOTAL_NUMBER": 200000, "NEXT_KEY": 100001},
                "TABLE_INF": {"@id": "0003410379"},
                "DATA_INF": {
                    "VALUE": [
                        {"@cat01": "854232911", "@area": "00105", "@time": "2025001111", "@unit": "thousand JPY", "$": "9876"},
                        {"@cat01": "854232911", "@area": "00106", "@time": "2025001111", "@unit": "thousand JPY", "$": "0"},
                        {"@cat01": "854232911", "@area": "00107", "@time": "2025001111", "@unit": "thousand JPY", "$": "-"},
                    ]
                },
            },
        }
    }
    cfgs = load_source_configs(Path("config/sources"))
    ad = JapanEStatAdapter(cfgs["trade_jp_estat"], synthetic_mode=True)
    recs = ad.parse(json.dumps(payload).encode("utf-8"))
    assert len(recs) == 3
    assert recs[0]["value"] == pytest.approx(9876.0)
    assert recs[0]["next_key"] == 100001
    assert recs[1]["value"] == 0.0  # true zero
    assert recs[2]["value"] is None  # '-' suppressed/missing
    assert recs[2]["status_marker"] == "-"


def test_jp_estat_parse_no_data_and_error() -> None:
    cfgs = load_source_configs(Path("config/sources"))
    ad = JapanEStatAdapter(cfgs["trade_jp_estat"], synthetic_mode=True)

    no_data = {"GET_STATS_DATA": {"RESULT": {"STATUS": 2, "ERROR_MSG": "No data"}}}
    assert ad.parse(json.dumps(no_data).encode("utf-8")) == []

    err = {"GET_STATS_DATA": {"RESULT": {"STATUS": 100, "ERROR_MSG": "Authentication failed"}}}
    with pytest.raises(AdapterFetchError, match="100"):
        ad.parse(json.dumps(err).encode("utf-8"))
