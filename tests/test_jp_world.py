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


def test_frozen_partner_review_preserves_strict_result_and_requires_world_and_archive_agreement():
    from scripts.review_japan import archive_comparison, change_digest

    old = dict(reporter="JP", source_id="trade_jp_estat", partner_native="50107",
               partner_name="107_モンゴル", amount=100000, native_code="854232921")
    new = dict(old, partner_native="50548", partner_name="548_レユニオン(仏)", amount=500)
    rows = [old, new]
    valid = archive_comparison(rows, {"MN": 100000}, 100500)
    assert valid["status"] == "partner_mismatch" and valid["archive_status"] == "within_tolerance"
    assert valid["mapping_additions"][0]["declarations"] == [{"native_code": "854232921", "yen": 500}]
    zero = archive_comparison([old, dict(new, amount=0)], {"MN": 100000}, 100000)
    assert zero["mapping_additions"][0]["declarations"][0]["yen"] == 0
    for archived, world in [({"MN": 99999}, 100500), ({"MN": 100000}, 100499),
                            ({"MN": 100000, "RE": 499}, 100500), ({"MN": 100000, "US": 0}, 100500)]:
        assert archive_comparison(rows, archived, world)["archive_status"] == "partner_mismatch"
    assert archive_comparison([old, dict(new, amount=2000)], {"MN": 100000}, 102000)["archive_status"] == "outside_tolerance"
    assert change_digest([["JP", "RE", 1]]) != change_digest([["JP", "RE", 2]])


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


def test_france_fields_distinguish_zero_missing_and_annual(monkeypatch):
    import json
    from scripts.japan_fields import CODES_2019, inspect_fields
    from memory_intel.ingestion.registry import build_default_registry

    table = "0003313965"
    def axis(key, name, entries):
        return {"@id": key, "@name": name, "CLASS": [
            {"@code": code, "@name": label} for code, label in entries]}

    axes = [axis("time", "年", [("2019000000", "2019年")]),
            axis("cat01", "項目", [("0", "年計_金額")] +
                 [(str(i), f"{i}月_金額") for i in range(1, 13)]),
            axis("cat02", "品目", [(c, c) for c in CODES_2019]),
            axis("cat03", "国", [("50210", "210_フランス")])]
    meta = {"GET_META_INFO": {"METADATA_INF": {"TABLE_INF": {"@id": table},
                                             "CLASS_INF": {"CLASS_OBJ": axes}}}}
    def cell(code, month, value):
        return {"@cat01": str(month), "@cat02": code, "@cat03": "50210", "@time": "2019000000",
                "@unit": "千円", "$": value}

    entries = [cell("854232929", i, "0" if i == 1 else "2") for i in range(1, 13)]
    entries.extend([cell("854232929", 0, "22"), cell("854232921", 1, "-")])
    def get(url, params, headers):
        assert params["cdCat03"] == "50210" and "cdCat01" not in params
        return json.dumps({"GET_STATS_DATA": {"RESULT": {"STATUS": 0}, "STATISTICAL_DATA": {
            "TABLE_INF": {"@id": table}, "DATA_INF": {"VALUE": entries}}}}).encode()

    monkeypatch.setenv("JAPAN_ESTAT_APP_ID", "fixture")
    adapter = build_default_registry().create_adapter("trade_jp_estat")
    def inspect():
        return inspect_fields(meta, adapter, get, 2019, {"2019-01": 0})
    report = inspect()
    jan = report["months"][0]
    assert jan["agrees"] and jan["numeric_cells"] == 1
    assert jan["fields"]["854232929"]["state"] == "zero"
    assert jan["fields"]["854232921"]["state"] == "marker"
    assert jan["fields"]["854232911"]["state"] == "absent"
    assert report["annual"]["854232929"] == dict(annual_yen=22000, agrees=True)
    assert report["annual"]["854232921"]["agrees"] is None
    assert not report["months"][1]["agrees"]
    axes[-1]["CLASS"].append({"@code": "50103", "@name": "103_韓国"})
    def all_fields(url, params, headers):
        assert "cdCat03" not in params and "cdCat01" not in params
        return get(url, dict(params, cdCat03="50210"), headers)

    entries.append(dict(cell("854232929", 1, "5"), **{"@cat03": "50103"}))
    batch = inspect_fields(meta, adapter, all_fields, 2019,
                           {"FR": {"2019-01": 0}, "KR": {"2019-01": 5000}, "DE": {"2019-01": 0}},
                           all_partners=True)
    assert batch["archive_only"] == ["DE"]
    assert batch["partners"]["FR"]["months"][0] == jan
    assert batch["partners"]["KR"]["months"][0]["agrees"]
    assert batch["partners"]["KR"]["months"][1]["observed_yen"] is None
    entries.pop()
    entries.append(entries[0])
    with pytest.raises(ValueError, match="Duplicate"):
        inspect()


def test_archive_april_spelling_and_ambiguous_headers():
    header = b"Exp or Imp,Year,HS,Value-Year,Value-Jan,Value-Feb,Value-Mar,Value-Apl"
    row = b"1,2009,854232100,10,1,2,3,4"
    def read(columns):
        return parse_values(columns + b"\n" + row, 2009, "export", ["854232"], 4)
    assert read(header)["2009-04", "export", "854232"] == 4000
    with pytest.raises(ValueError, match="schema"):
        read(header + b",Value-Apr")


def test_native_code_comparison_detects_offsetting_errors():
    from scripts.japan_commodity import compare_codes
    raw = (HEADER + "1,2026,854232911,3,1,2,0\n1,2026,854232921,3,2,1,0\n").encode()
    native = parse_values(raw, 2026, "export", ["854232"], 2, by_code=True)
    rows = [dict(month=m, flow=f, native_code=c, amount=3000-v, native_label=c)
            for (m, f, c), v in native.items()]
    assert sum(r["amount"] for r in rows) == sum(native.values()) == 6000
    checks, labels = compare_codes(2026, rows, native)
    assert len(checks) == 156 and list(checks.values()).count("different") == 4
    assert checks["2026-03-export-854232911"] == "missing"
    assert len(labels) == 2
