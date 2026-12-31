import json

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from memory_intel.orchestration.revisions import check_release, compare


def release(root, version, values, financial):
    for name in ("national", "context"):
        (root / name).mkdir(parents=True)
        (root / name / "active.txt").write_text(version)
    folder = root / "national" / version
    folder.mkdir()
    rows = []
    detail = []
    for partner, amount, usd, valuation in values:
        item = dict(reporter="JP", partner=partner, month="2026-01", flow="export",
                    source_id="trade_jp_estat", usd=usd, valuation=valuation)
        rows.append(dict(item, hs6="854232", native_value=amount, native_currency="JPY", revision="HS2022"))
        detail.append(dict(item, native_code="854232911", currency="JPY", amount=amount, label="DRAM"))
    pq.write_table(pa.Table.from_pylist(rows), folder/"panel_JP_2026-01.parquet")
    pq.write_table(pa.Table.from_pylist(detail), folder/"detail_JP_2026-01.parquet")
    metrics = [dict(source="filings_sec_edgar", company="Micron", period="2026", metric=k,
                    unit="USD", value=v) for k,v in financial.items()]
    (root/"context"/(version+".json")).write_text(json.dumps({"financials":metrics}))
    return root


def test_release_regression_even_when_counts_match(tmp_path):
    old = release(tmp_path/"old", "v20261230_000000", [
        ("US",0,0,"FOB"), ("CN",100,1,"FOB"), ("TW",200,2,"FOB"),
        ("HK",150,2,"FOB"), ("SG",0,0,"FOB")], {"Revenue":10,"Cash":0,"Margin":1})
    new = release(tmp_path/"new", "v20261231_000000", [
        ("DE",0,0,"FOB"), ("CN",110,1.1,"FOB"), ("TW",200,2.5,"FOB"),
        ("HK",150,2,"CIF"), ("SG",0,0,"FOB")], {"Revenue":11,"Debt":1,"Cash":None})
    output = tmp_path/"audit"
    with pytest.raises(ValueError, match="disappeared"):
        check_release(old, new, output)
    report = json.loads((output/"summary.json").read_text())
    assert report["lost_trade_records"] == 2
    assert report["panel"] == report["detail"] == dict(added=1,removed=1,revised=1,
                                                       unchanged=1,basis_changed=1,conversion_changed=1)
    assert report["financials"] == dict(added=1,removed=1,revised=1,withdrawn=1)
    changes = {r["partner"]:r for r in pq.read_table(output/"panel_changes.parquet").to_pylist()}
    assert changes["US"]["previous_usd"] == 0 and changes["US"]["current_usd"] is None
    assert changes["HK"]["delta_usd"] is None
    assert changes["TW"]["delta_usd"] == 0.5
    assert changes["CN"]["delta_usd"] == pytest.approx(0.1)
    assert "SG" not in changes


def test_staged_comparison_never_requires_promotion(tmp_path):
    values = [("US",0,0,"FOB")]
    old = release(tmp_path/"old","v20261230_000000",values,{"Revenue":1})
    new = release(tmp_path/"new","v20261231_000000",values,{"Revenue":1})
    pointer = new/"national/active.txt"
    pointer.unlink()
    report = check_release(old,new,tmp_path/"audit",candidate_vintage="v20261231_000000")
    assert not pointer.exists() and report["lost_trade_records"] == 0
    assert report["financials"] == report["panel"] == {"unchanged":1}
    with pytest.raises(FileExistsError):
        compare(old,old,tmp_path/"audit")
    with pytest.raises(ValueError,match="Ambiguous"):
        duplicate = release(tmp_path/"dup","v20261231_000001",values*2,{})
        compare(old,duplicate,tmp_path/"other")
