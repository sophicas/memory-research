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


def _save_disclosures(root, *rows):
    directory = root / "disclosures"
    directory.mkdir(exist_ok=True)
    manifest = dict(schema_version=1, vintage="stamp", data_label="REAL_PARTIAL", records=rows)
    (directory/"active.json").write_text(json.dumps(manifest), encoding="utf8")


def _monthly(**changes):
    row = dict(company_id="TW:8299", company="Phison", source="TPEx MOPS", period="2026-10-01",
               metric="Revenue", basis="month", scope="monthly reported revenue", unit="TWD",
               currency="TWD", value=0, retrieved="2026-11-16", vintage="v1", source_date="2026-11-15",
               url="https://example.org/report")
    return dict(row, **changes)


def test_disclosure_history_loss_blocks_staging_even_with_replacement(tmp_path):
    values = [("US",0,0,"FOB")]
    old = release(tmp_path/"old","v20261230_000000",values,{})
    new = release(tmp_path/"new","v20261231_000000",values,{})
    _save_disclosures(old, _monthly())
    _save_disclosures(new, _monthly(period="2026-11-01", value=1))
    with pytest.raises(ValueError, match="Taiwan disclosure"):
        check_release(old, new, tmp_path/"audit", candidate_vintage="v20261231_000000")
    report = json.loads((tmp_path/"audit/summary.json").read_text())["disclosures"]
    assert report["counts"] == {"added":1, "removed":1}
    assert report["history_losses"] == 1
    assert report["phison_latest"] == "2026-11-01" and report["phison_status"] == "reported"
    rows = [json.loads(line) for line in (tmp_path/"audit/disclosure_changes.jsonl").read_text().splitlines()]
    assert rows[0]["previous"]["value"] == 0 and rows[0]["delta"] is None


@pytest.mark.parametrize("change,status,loss,delta", [
    (dict(retained=True), "retained", 0, 0),
    (dict(source_date="2026-11-14"), "evidence_regressed", 1, 0),
    (dict(value=10, source_date="2026-11-17"), "revised", 1, 10),
    (dict(value=10, source_date="2026-11-17", revisions=[dict(value=0, source_date="2026-11-15")]),
     "revised", 0, 10),
    (dict(unit="TWD thousands"), "basis_changed", 1, None),
])
def test_disclosure_changes(tmp_path,change,status,loss,delta):
    from memory_intel.orchestration.revisions import _compare_disclosures

    a,b = tmp_path/"a", tmp_path/"b"
    a.mkdir()
    b.mkdir()
    _save_disclosures(a, _monthly())
    _save_disclosures(b, _monthly(**change))
    report = _compare_disclosures(a,b,tmp_path)
    assert report["counts"] == {status:1} and report["history_losses"] == loss
    assert json.loads((tmp_path/"disclosure_changes.jsonl").read_text())["delta"] == delta
    if change.get("retained"):
        assert report["phison_status"] == "retained" and report["retained"] == 1
        reverse = _compare_disclosures(b,a,tmp_path)
        assert reverse["counts"] == {"resumed":1}


def test_invalid_disclosures_are_not_treated_as_an_empty_history(tmp_path):
    from memory_intel.orchestration.revisions import _compare_disclosures

    for rows in [[_monthly(),_monthly()], [_monthly(value=float("nan"))],
                 [_monthly(source="TWSE MOPS")], [_monthly(url="invalid")]]:
        _save_disclosures(tmp_path, *rows)
        with pytest.raises(ValueError):
            _compare_disclosures(tmp_path,tmp_path,tmp_path)


def test_financial_evidence_and_scope_changes(tmp_path):
    from memory_intel.orchestration.revisions import _compare_financials

    values = [("US",0,0,"FOB")]
    old = release(tmp_path/"old","v20261230_000000",values,{"Revenue":10,"Cash":0,"Margin":1})
    new = release(tmp_path/"new","v20261231_000000",values,{"Revenue":20,"Cash":0,"Margin":1})
    path = new/"context/v20261231_000000.json"
    data = json.loads(path.read_text())
    rows = data["financials"]
    rows[0].update(scope="segment")
    rows[1].update(filing="updated")
    rows[2].update(concept="new tag")
    path.write_text(json.dumps(data))
    assert _compare_financials(old,new,tmp_path) == dict(scope_changed=1, refiled=1, evidence_changed=1)
    assert all(json.loads(r)["delta"] is None for r in (tmp_path/"financial_changes.jsonl").read_text().splitlines())
