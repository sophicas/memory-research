import httpx
import pytest

from memory_intel.orchestration.tpex import CSV_URL, JSON_URL, fetch_phison, parse_issuer


def test_fallback_csv(tmp_path):
    def handle(request):
        if str(request.url) == JSON_URL:
            return httpx.Response(503)
        assert str(request.url) == CSV_URL
        return httpx.Response(200, content=(
            '\ufeff出表日期,公司代號,資料年月,營業收入-當月營收\r\n'
            '1151212, 8299 ,115/11,"2,345"\r\n'
        ).encode())
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        row, attempts = fetch_phison(client, tmp_path, "2026-12-31")
    assert attempts == [("json","http_503"),("csv","reported")]
    assert row["value"] == 2345000 and row["url"] == CSV_URL
    assert row["period"] == "2026-11-01" and row["source_date"] == "2026-12-12"
    assert (tmp_path/"twse_tpex_monthly.csv").exists()


def test_duplicate_is_not_silently_replaced(tmp_path):
    item = {"公司代號":"8299","資料年月":"2026-09","營業收入-當月營收":0}
    assert parse_issuer([item])[:2] == ("2026-09-01",0)
    with httpx.Client(transport=httpx.MockTransport(lambda _:httpx.Response(200,json=[item,item]))) as client:
        row, attempts = fetch_phison(client,tmp_path,"2026-12-31")
    assert row is None and attempts == [("json","duplicate_issuer")]


@pytest.mark.parametrize("field,value,reason", [
    ("資料年月","11513","invalid_period"), ("公司代號","2344","issuer_absent"),
    ("營業收入-當月營收","NaN","invalid_amount"), ("營業收入-當月營收","1,23","invalid_amount")
])
def test_issuer_checks(field,value,reason):
    item = {"公司代號":"8299","資料年月":"11510","營業收入-當月營收":"123"}
    item[field] = value
    with pytest.raises(ValueError, match=reason):
        parse_issuer([item])
