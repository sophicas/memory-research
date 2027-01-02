import json

import pyarrow as pa
import pytest
from scripts import japan_partner_extension as ext
from scripts import stage_japan_partners as stage


@pytest.mark.parametrize("field", ["first_digest", "declaration_digest"])
def test_csv_rejects_changed_declarations(monkeypatch, field):
    report = dict(first_digest=ext.CSV_FIRST, declaration_digest=ext.CSV_NEXT)
    monkeypatch.setattr(ext, "review_extension", lambda path: report)
    assert ext.compare_csv("candidate") == report
    report[field] = "changed"
    with pytest.raises(ValueError, match="tariff codes or yen"):
        ext.compare_csv("candidate")


def raw(**fields):
    row = dict(month="2018-01", flow="export", reporter="JP", source_id="trade_jp_estat",
               currency="JPY", valuation="FOB", native_code="847180001", native_label="test",
               partner_native="50314", partner_name="314_バーミュダ(英)", amount=0,
               reason="unmapped_or_aggregate")
    return row | fields


@pytest.mark.parametrize("fields", [
    dict(amount=v) for v in (-1, True, 1.5, float("nan"), float("inf"), "0", None)
] + [
    dict(source_id="other"), dict(reporter="US"), dict(currency="USD"), dict(valuation="CIF"),
    dict(reason="missing_fx"), dict(native_code="847180"), dict(partner_native="314"),
    dict(partner_name="314_バーミュダ(英) "), dict(partner="BM"), dict(native_label=""),
    dict(partner_native="50616", partner_name="616_ピトケルン(英)"),
])
def test_reject_bad_evidence(fields):
    with pytest.raises(ValueError, match="Invalid excluded|Unexpected archived"):
        ext._partition([raw(**fields)], set())


def test_duplicate_conflict_and_incomplete_inventory():
    with pytest.raises(ValueError, match="Duplicate"):
        ext._partition([raw(), raw(amount=1)], set())
    with pytest.raises(ValueError, match="conflicts"):
        ext._partition([raw()], {("2018-01", "export", "847180", "BM")})
    with pytest.raises(ValueError, match="inventory"):
        ext._partition([raw(partner_native="40314")], set())


def test_finished_candidate(tmp_path, monkeypatch):
    monkeypatch.setattr(ext, "FILES", {2018: ("export", "import", 1)})
    candidate = "v20270101_123456"
    folder = tmp_path / "national" / candidate
    folder.mkdir(parents=True)
    panel = folder / "panel_JP_2018-01.parquet"
    ext.pq.write_table(pa.Table.from_pylist([
        dict(month="2018-01", flow="export", hs6="847180", partner="US")]), panel)
    group, label = stage.GROUP_326
    rows = [raw(native_code=f"847180{i:03}", amount=1000.0 if i else 0) for i in range(276)]
    rows.extend(raw(native_code=f"847180{i:03}", partner_native=group, partner_name=label)
                for i in range(358))
    prefix = ["2018-01", "export", "847180"]
    residual = prefix + [group, label, 358]
    fingerprint = ext.change_digest([prefix + ["50314", "314_バーミュダ(英)", 276], residual])
    monkeypatch.setattr(stage, "EXCLUSION_DIGEST", fingerprint)
    monkeypatch.setattr(ext, "EXCLUSION_DIGEST", fingerprint)
    monkeypatch.setattr(ext, "ADDITIONAL_DIGEST", ext.change_digest([prefix + ["50314", "BM", 276]]))
    monkeypatch.setattr(ext, "REMAINING_DIGEST", ext.change_digest([residual]))
    report = dict(base=ext.VINTAGE, fx_base=ext.BASE, candidate=candidate,
                  key_digest=ext.V1_CHANGE_DIGEST, exclusion_digest=fingerprint,
                  declaration_digest=ext.change_digest([]),
                  years={"2018": {"months": {"2018-01": {"excluded": rows, "additions": []}}}},
                  files={panel.name: ext.digest(panel)})

    def review():
        (tmp_path / "verification.json").write_text(json.dumps(report))
        return ext.review_extension(tmp_path)

    result = review()
    assert result["remaining"] == rows[276:]
    assert result["positive"] == 275
    assert result["additions"][0] == dict(month="2018-01", flow="export", product="847180",
                                          code="50314", partner="BM", native_code="847180000", yen=0)
    rows.reverse()
    assert review()["declaration_digest"] == result["declaration_digest"]
    rows[-1]["amount"] = 1
    assert review()["declaration_digest"] != result["declaration_digest"]
    rows[-1]["month"] = "2018-02"
    with pytest.raises(ValueError, match="wrong month"):
        review()
    rows[-1]["month"] = "2018-01"
    monkeypatch.setattr(ext, "REMAINING_DIGEST", "wrong")
    with pytest.raises(ValueError, match="archived review"):
        review()
    panel.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Changed weekly panel"):
        review()
