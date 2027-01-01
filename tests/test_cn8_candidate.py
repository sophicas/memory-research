import json
from types import SimpleNamespace

import pyarrow.parquet as pq
import pytest

from scripts.cn8_candidate import CODES, collect, reconcile


def test_per_corridor_controls_cannot_cancel():
    def cell(partner, code, value):
        return dict(month="2010-01", reporter="DE", partner=partner,
                    flow="export", hs6=code, euros=value)

    rows = [cell("US", "854232", 0), cell("US", "85423210", 1),
            cell("CN", "854232", 2), cell("CN", "85423231", 1),
            cell("JP", "854232", 0), cell("KR", "85423231", 0)]
    assert reconcile(rows, ["2010-01"])[0]["checks"] == dict(
        excess=1, partial=1, missing_detail=1, missing_parent=1)
    with pytest.raises(ValueError, match="Duplicate"):
        reconcile(rows + rows, ["2010-01"])
    with pytest.raises(ValueError, match="month missing"):
        reconcile(rows, ["2010-01", "2010-02"])


def test_historical_cn8_isolated_with_annual_classification(tmp_path):
    def get(url, params):
        if url != "comext":
            return ("TIME_PERIOD,OBS_VALUE\n" + "".join(
                f"2010-{m:02d},1.25\n" for m in range(1, 13))).encode()
        assert params["product"] == CODES and len(params["time"]) == 1
        assert len(params["reporter"]) <= 14
        return json.dumps(dict(months=params["time"], reporter=params["reporter"][0], dimension=dict(product=dict(
            category=dict(label={k: k for k in CODES}))))).encode()

    def parse(raw):
        for month in json.loads(raw)["months"]:
            for code in ("854232", "85423210"):
                yield dict(freq="M", flow="1", partner="US", reporter=json.loads(raw)["reporter"], product=code,
                           time=month, value=4, indicators="VALUE_IN_EUROS")

    root = tmp_path / "cn"
    report = collect(root, SimpleNamespace(parse=parse, base_url="comext"), get, 2010, 2010)
    assert report["totals"] == {"exact": 24}
    assert report["status"] == "research_only" and not list(tmp_path.rglob("active.txt"))
    row = pq.read_table(root / "detail_2010-01.parquet").to_pylist()[0]
    assert row["cn8"] == "85423210" and "hs6" not in row
    assert row["revision"] == "HS2007" and row["cn_year"] == 2010 and row["usd"] == 5

    from scripts.compare_cn8_live import controls
    months = [p["month"] for p in report["periods"]]
    assert len(controls(root, months)) == 24
    (root / "detail_2010-01.parquet").write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        controls(root, months)


def test_live_comparison_checks_native_rows_and_completeness():
    from scripts.compare_cn8_live import compare, COMEXT, VINTAGE

    month = "2010-01"
    key = month, "DE", "AN", "export"
    expected = {key: dict(revision="HS2007", euros=0, usd=0, kg=None)}
    row = dict(period_key=month, reporter_code_native="DE", partner_code_native="AN",
               flow_code="export", vintage_id=VINTAGE, is_synthetic=False, source_id=COMEXT,
               native_currency="EUR", product_code_native="854232", classification_revision="HS2007",
               native_value=0, canonical_usd_value=0, quantity_1=None)
    def run(rows, total=1):
        def get(url, params):
            assert params["counting"] == "declarations"
            return json.dumps(dict(rows=rows, total_count=total, page=1, page_size=500,
                                   counting="declarations", snapshot_meta=dict(snapshot_id="history:"+VINTAGE)))
        return compare(expected, [month], get)
    assert run([row])["matched"] == {"exact_historical": 1}
    assert run([dict(row, native_value=None)])["differences"][month] == {"eur": 1}
    assert run([dict(row, partner_code_native="US")])["differences"][month] == {
        "candidate_only": 1, "live_only": 1}
    with pytest.raises(ValueError, match="Duplicate"):
        run([row, row], 2)
    with pytest.raises(ValueError, match="incomplete"):
        run([])


def test_staged_cn8_controls_and_classification(tmp_path):
    import duckdb
    import pyarrow as pa
    from scripts.stage_cn8 import validate_month, check_parents
    from memory_intel.orchestration.history import query_cn8_report
    vintage = "v20270101_000000_cn"
    root = tmp_path / "cn8" / vintage
    root.mkdir(parents=True)
    month = "2010-01"
    child, parent = root / "panel_2010-01.parquet", tmp_path / "parent.parquet"
    row = dict(month=month, reporter="DE", partner="US", flow="export", euros=2, usd=3)
    pq.write_table(pa.Table.from_pylist([dict(row, cn8="85423210")]), child)
    pq.write_table(pa.Table.from_pylist([dict(row, hs6="854232"),
                                        dict(row, hs6="854232", partner="AN")]), parent)
    with duckdb.connect() as db:
        assert validate_month(db, child, month) == 1
        assert check_parents(db, [child], [parent]) == 1
        result, audit = query_cn8_report(tmp_path, vintage=vintage, parent_files=[str(parent)])
        assert result[0]["label"] == "Multichip ICs"
        assert audit["exports"]["shortfall"] == 0
        pq.write_table(pa.Table.from_pylist([dict(row, cn8="85423219", euros=3)]), child)
        with pytest.raises(ValueError, match="Invalid CN"):
            validate_month(db, child, month)
        with pytest.raises(ValueError, match="parent mismatch"):
            check_parents(db, [child], [parent])


def test_import_trace_keeps_zero_and_missing_separate():
    from scripts.trace_cn8 import locate
    parents = {("2023-01", "DE", p): 0 for p in ("CN", "JP", "KR")}
    parents["2023-01", "DE", "US"] = 5
    children = [dict(month="2023-01", reporter="DE", partner=p, flow="import", cn8="85423231", euros=v)
                for p, v in [("CN", 0), ("KR", 1), ("US", 4), ("MY", 0)]]
    assert {r["partner"]: r["status"] for r in locate(parents, children)} == {
        "KR": "excess", "JP": "missing_detail", "MY": "missing_parent", "US": "shortfall"}
    with pytest.raises(ValueError, match="Duplicate"):
        list(locate(parents, children + children))


def test_unrounded_cn8_comparison_fails_on_real_cent_difference():
    from scripts.trace_cn8 import verify_mix, COMEXT
    row = dict(source=COMEXT, month="2022-01", flow="import", label="DRAM", usd=10.005000001)
    verify_mix([row], [dict(row, usd=10.004999999)])
    with pytest.raises(ValueError, match="differs"):
        verify_mix([row], [dict(row, usd=10.015)])
    with pytest.raises(ValueError, match="Coverage"):
        verify_mix([row], [])


def test_official_xx_must_match_each_gap_before_use():
    from scripts.cn8_residual import reconcile, RESIDUAL
    def cell(partner, code, euros):
        return dict(month="2022-01", reporter="DK", partner=partner, flow="import",
                    hs6=code, euros=euros)
    rows = [cell("TW", "854232", 8), cell("TW", "85423231", 5), cell("TW", RESIDUAL, 3),
            cell("HK", "854232", 3), cell("HK", RESIDUAL, 3),
            cell("ID", "854232", 0), cell("ID", RESIDUAL, 0),
            cell("CN", "854232", 4), cell("CN", RESIDUAL, 2),
            cell("US", "854232", 2), cell("US", RESIDUAL, 4),
            cell("JP", "854232", 2), cell("JP", RESIDUAL, 0), cell("JP", "85423231", 2)]
    stats, out = reconcile(rows)
    assert stats == dict(shortfall=1, missing_detail=2, xx_zero_with_numeric=1, xx_mismatch=2)
    assert [r["partner"] for r in out] == ["TW", "HK", "ID", "JP"]
    assert out[2]["case"] == "missing_detail" and out[2]["euros"] == 0
    assert out[3]["case"] == "xx_zero_with_numeric"
    assert all(r["cn8"] == RESIDUAL and "hs6" not in r for r in out)
    with pytest.raises(ValueError, match="duplicate"):
        reconcile(rows + rows)


def test_xx_staging_requires_exact_keys_and_zero_evidence():
    from scripts.stage_xx import reconcile, index_rows
    row = dict(month="2022-01", reporter="DK", partner="TW", source_id="trade_eurostat_comext",
               flow="import", cn8="854232XX", revision="HS2022", euros=0, usd=0)
    assert index_rows([row])["2022-01"] == [row]
    with pytest.raises(ValueError, match="duplicate"):
        index_rows([row, row])
    with pytest.raises(ValueError, match="Invalid"):
        index_rows([dict(row, source_id="trade_un_comtrade")])
    parent = {("2022-01", "DK", "TW"): 0}
    reconcile([row], parent)
    with pytest.raises(ValueError, match="Combined"):
        reconcile([], parent)
    with pytest.raises(ValueError, match="Combined"):
        reconcile([dict(row, euros=1)], parent)
