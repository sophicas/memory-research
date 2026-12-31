import pytest

from memory_intel.orchestration.jp_world import parse_values


HEADER = "Exp or Imp,Year,HS,Value-Year,Value-Jan,Value-Feb,Value-Mar\n"


def parse(rows):
    return parse_values((HEADER + rows).encode("utf-8-sig"), 2026, "export", ["854232"], 2)


def test_japan_commodity_totals_use_native_codes_and_published_months_only():
    values = parse("1,2026,'854232',8,0,8,0\n1,2026,'854232921',5,0,5,0\n1,2026,854232911,3,0,3,0\n")
    assert values == {("2026-01", "export", "854232"): 0, ("2026-02", "export", "854232"): 8000}


def test_incomplete_commodity_is_not_zero():
    values = parse("1,2026,854232921,0,,0,0\n1,2026,854232911,3,2,1,0\n")
    assert values == {("2026-02", "export", "854232"): 1000}


@pytest.mark.parametrize("row", [
    "2,2026,854232921,5,2,3,0", "1,2025,854232921,5,2,3,0",
    "1,2026,854232921,6,2,3,0", "1,2026,854232921,5,2,-3,0",
    "1,2026,854232,5,2,3,0", "1,2026,854232921,5,2,3,0\n" * 2,
])
def test_incompatible_or_duplicate_commodity_file(row):
    with pytest.raises(ValueError):
        parse(row)


def test_failed_cell_partner_diagnostics_separate_new_mapping_from_exclusions():
    from scripts.review_japan import partner_cells, reconcile

    row = dict(month="2017-02", flow="export", reporter="JP", source_id="trade_jp_estat",
               currency="JPY", native_code="847150000", partner_name="107_モンゴル", partner_native="107", amount=9000)
    unknown = dict(row, partner_name="999_Unknown territory", partner_native="999", amount=1000)
    rows = [row, unknown, dict(row, flow="import"), dict(row, native_code="847180000"),
            dict(unknown, month="2017-03")]
    key = ("2017-02", "export", "847150")
    result = reconcile(partner_cells(rows)[key], {"MN": 9000}, 10000)
    assert result["all_rows_match_world"] and result["status"] == "outside_tolerance"
    assert result["excluded"] == [dict(code="999", label="999_Unknown territory", rows=1, eligible=False)]
    grouped = dict(unknown, partner_native="50326", partner_name="326_蘭領アンティール")
    result = reconcile([row, grouped], {"MN": 9000}, 10000)
    assert result["status"] == "within_tolerance" and result["exact"]
    assert result["bilateral_difference_pct"] == -10 and result["excluded"][0]["eligible"]
    assert reconcile([row, grouped], {"MN": 8000, "US": 1000}, 10000)["status"] == "partner_mismatch"
    assert reconcile([grouped], {}, 1000)["status"] == "bilateral_unavailable"
    assert reconcile([dict(row, amount=0)], {"MN": 0}, 0)["status"] == "both_zero"
    assert reconcile([row], {"MN": 9000}, None)["status"] == "world_unavailable"
    with pytest.raises(ValueError):
        partner_cells([grouped, grouped])


def test_batched_japan_measures_use_metadata_and_preserve_months(monkeypatch, tmp_path):
    from memory_intel.orchestration import jp_trade

    axes = [
        ("time", "年", [("2025000000", "2025年")]),
        ("cat01", "金額", [("03", "1月_金額"), ("09", "2月_金額")]),
        ("cat02", "品目", [("854232001", "SRAM")]),
        ("cat03", "国", [("105", "中国")]),
    ]
    definitions = [{"@id": k, "@name": name, "CLASS": [{"@code": c, "@name": n} for c, n in values]}
                   for k, name, values in axes]
    monkeypatch.setattr(jp_trade, "metadata", lambda path: {"GET_META_INFO": {"METADATA_INF": {
        "TABLE_INF": {"@id": path.stem}, "CLASS_INF": {"CLASS_OBJ": definitions}}}})

    class Adapter:
        source_id = "trade_jp_estat"

        def build_request(self, stats_data_id, dimensions, start_position):
            assert dimensions["cat01"] == "03,09"
            return stats_data_id, start_position

        def parse(self, raw):
            table, position = raw
            return [dict(stats_data_id=table, dimensions=dict(time="2025000000", cat01=measure,
                         cat02="854232001", cat03="105"), unit="千円", value=position,
                         next_key=2 if position == 1 else None)
                    for measure in (["09"] if position == 1 else ["03"])]

    def fetch(periods):
        return list(jp_trade.japan_months(tmp_path, Adapter(), lambda *args: args, periods, "854232"))

    rows = fetch(["2025-01", "2025-02"])
    assert [(r["month"], r["amount"]) for r in rows] == [("2025-02", 1000), ("2025-01", 2000)] * 2
    with pytest.raises(ValueError):
        fetch(["2025-01", "2026-02"])


@pytest.mark.parametrize("status, expected", [(200, 2), (429, 1), (204, 1), (503, 3)])
def test_commodity_download_retries_disconnect_without_retrying_quota(monkeypatch, status, expected):
    import httpx
    from scripts.review_japan import commodity_file
    from scripts import watch_publications

    attempts = []
    monkeypatch.setattr(watch_publications.time, "sleep", lambda _: None)

    def serve(request):
        attempts.append(request.url.params["statInfId"])
        if status == 200 and len(attempts) == 1:
            raise httpx.RemoteProtocolError("closed")
        return httpx.Response(status, content=b"commodity" if status == 200 else b"")

    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        if status == 200:
            assert commodity_file(client, "001") == b"commodity"
        else:
            with pytest.raises((RuntimeError, ValueError)):
                commodity_file(client, "001")
    assert attempts == ["001"] * expected
