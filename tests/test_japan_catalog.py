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


def test_native_year_controls_keep_incomplete_distinct():
    from scripts.japan_annual import audit
    months = [f"2013-{i:02}" for i in range(1, 13)]
    code = "854232100"
    names = {"50335": "335_セントクリストファー・ネービス"}
    rows = [dict(partner_native="50335", partner_name=names["50335"], native_code=code,
                 month=m, amount=0, reporter="JP", source_id="trade_jp_estat") for m in months]
    values = {(m, code): {"yen": 0} for m in months + ["annual"]}
    def check():
        return audit(rows, names, {"50335": values}, months, [code])["counts"]
    assert check() == dict(exact=1, compared=12, differences=0, mapped=12)
    values["annual", code]["yen"] = 1
    assert check()["conflict"] == 1
    values[months[0], code]["yen"] = None
    assert check()["incomplete"] == check()["differences"] == check()["markers"] == 1


@pytest.mark.parametrize("number,label,iso", [
    ("317", "タークス及びカイコス諸島(英)", "TC"), ("332", "英領バージン諸島", "VG"),
    ("335", "セントクリストファー・ネービス", "KN"), ("548", "レユニオン(仏)", "RE"),
    ("622", "米領オセアニア", None)])
def test_japan_historical_partners(number, label, iso):
    from memory_intel.orchestration.national import resolve_partner
    row = dict(reporter="JP", source_id="trade_jp_estat", partner_native="50"+number,
               partner_name=number+"_"+label)
    assert resolve_partner(row) == iso
    assert resolve_partner(dict(row, partner_native="50999")) is None


def test_early_commodity_pdf_uses_values_only_and_keeps_zeros():
    from scripts.japan_commodity import pdf_cells, PDF, CSV
    assert len(set(PDF.values())) == 48 and len(set(CSV.values())) == 16
    row = " 8542.32-100 NO 17 0 200 99"
    assert pdf_cells(row) == {"854232100": (0, 99000)}
    assert pdf_cells("８５４２．３２ − １００ NO 17 0 200 99") == pdf_cells(row)
    assert pdf_cells(row.replace("-", "\u2011")) == pdf_cells(row)
    for bad in (row+"\n"+row, row.replace("NO", "KG"), "8542.32-100 NO 4 - 44 6", ""):
        with pytest.raises(ValueError):
            pdf_cells(bad)


def test_early_world_includes_groups_and_never_imputes_absent_cells():
    from scripts.japan_commodity import compare
    r = dict(month="2007-02", flow="export", native_code="854232100", currency="JPY",
             source_id="trade_jp_estat", partner="US", amount=5000)
    world = {("2007-02","export","854232"): 7000, ("2007-02","import","854232"): 0}
    assert compare([r, dict(r, partner=None, amount=2000)], world) == {
        "2007-02-export":"exact", "2007-02-import":"missing"}
    assert compare([r],world)["2007-02-export"] == "different"
