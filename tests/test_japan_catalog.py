import pytest

from scripts.japan_catalog import catalog, inspect_table


def test_catalog_keeps_national_commodity_tables_only():
    positions = []
    def get(endpoint, params):
        assert endpoint == "getStatsList" and params["statsCode"] == "00350300"
        positions.append(params["startPosition"])
        if len(positions) == 1:
            rows = [{"@id": "0003313965", "TITLE": {"$": "普通貿易統計 全国分 品別国別表 （輸出）"}},
                    {"@id": "0003228205", "TITLE": "確定 航空貨物品別国別表 (輸出)"},
                    {"@id": "0003228219", "TITLE": "確定 海上コンテナ貨物品別国別表 (輸出)"},
                    {"@id": "0003228240", "TITLE": "税関別品別国別表 (輸出)"},
                    {"@id": "0003228272", "TITLE": "概況品別国別表 (輸出)"}]
        else:
            rows = {"@id": "0003313966", "TITLE": "品別国別表 (輸入)"}
        return {"GET_STATS_LIST": {"DATALIST_INF": {
            "TABLE_INF": rows, "RESULT_INF": {"NEXT_KEY": 4} if len(positions) == 1 else {}}}}
    assert set(catalog(get)) == {"0003313965", "0003313966"}
    assert positions == [1, 4]


def test_catalog_excludes_request_envelope_and_other_products():
    def get(*_):
        return {"GET_META_INFO": {"PARAMETER": {"appId": "secret-marker"},
                "METADATA_INF": {"TABLE_INF": {"@id": "0003313965"},
                "CLASS_INF": {"CLASS_OBJ": [{"@id": "cat01", "@name": "品目", "CLASS": [
                    {"@code": "854232100", "@name": "memory"},
                    {"@code": "854231100", "@name": "unrelated"}]}]}}}}
    result = inspect_table(get, "0003313965")
    assert result["axes"][0]["sample"] == {"854232100": "memory"}
    assert "secret-marker" not in str(result)
    with pytest.raises(ValueError, match="Wrong table"):
        inspect_table(get, "0003313966")


def test_historical_periods_keep_zero_and_unresolved_evidence():
    from scripts.japan_early import summarize, trade_tables

    with pytest.raises(ValueError):
        trade_tables(2006)
    assert trade_tables(2007) == trade_tables(2010) == ("0003228117", "0003228184")
    assert trade_tables(2011) == trade_tables(2015) == ("0003228118", "0003228185")
    assert trade_tables(2016) == trade_tables(2017)
    months = ["2011-12", "2012-01"]
    rows = [dict(reporter="JP", partner_native="999", partner_name="unknown", flow=f, month=m,
                 native_code="854232100", currency="JPY", amount=0, source_id="trade_jp_estat")
            for m in months for f in ("export", "import")]
    rates = {(m,"JPY"):0.01 for m in months}
    stats = summarize(rows, months, rates)
    assert stats["zero"] == 4 and stats["unresolved"][0]["rows"] == 4
    assert rows[0]["revision"] == "HS2007" and rows[-1]["revision"] == "HS2012"
    assert rows[-1]["table"] == "0003228185" and rows[-1]["partner"] is None
    with pytest.raises(ValueError, match="Missing"):
        summarize(rows[:-1], months, rates)
    with pytest.raises(ValueError, match="Unexpected"):
        summarize(rows+rows, months, rates)
