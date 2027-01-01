import pytest

from scripts.japan_catalog import catalog, inspect_table


def test_catalog_keeps_national_commodity_tables_only():
    positions = []
    def get(endpoint, params):
        assert endpoint == "getStatsList" and params["statsCode"] == "00350300"
        positions.append(params["startPosition"])
        if len(positions) == 1:
            rows = [{"@id": "0003313965", "TITLE": {"$": "普通貿易統計 全国分 品別国別表 （輸出）"}},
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
