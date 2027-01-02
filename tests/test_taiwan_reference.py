import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from memory_intel.ingestion.adapters.taiwan import audit_reference, ram_checkpoint
from memory_intel.ingestion.errors import AdapterFetchError
from memory_intel.ingestion.registry import build_default_registry

CAT = "貨品號列,實施日期,截止日期,中文貨名,英文貨名\n"
TOTAL = ("年度,月份,出口總值(新臺幣千元),出口(新臺幣千元),復出口(新臺幣千元),"
         "進口總值(新臺幣千元),進口(新臺幣千元),復進口(新臺幣千元),出入超(新臺幣千元),備註\n")


def test_catalogue_open_end_and_whitespace_trailer():
    raw = (CAT + "85423200216,0980101,9999999,測試,Die\r\n \r\n").encode("utf-8-sig")
    record, = audit_reference(raw, 5971)["records"]
    assert record["start"] == "2009-01-01" and record["end"] is None
    for invalid in (raw.replace(b"0980101", b"9999999"), raw.replace(b"9999999", b"9999998"),
                    raw + b"854232\n", raw + b",,,,\n", raw + b"85423200216,1130101,,A,B\n"):
        with pytest.raises(ValueError):
            audit_reference(invalid, 5971)


def test_reference_date_distinguishes_ram_forms_and_check_digits():
    raw = (CAT + "85423200216,1121030,,測試,Die\n85423200225,1121031,,測試,Wafer\n"
           "85423200230,1121030,,測試,Wrong check digit\n85423200332,1120101,1121030,測試,IC\n"
           "8542320090,1120101,,測試,Other\n").encode()
    result = ram_checkpoint(audit_reference(raw, 5971)["records"])
    assert len(result["codes"]) == 6
    assert [(r["family"], r["form"]) for r in result["codes"] if r["present"]] == [
        ("DRAM", "die"), ("SRAM", "IC")]


def test_commodity_history_preserves_check_digit_and_expiry():
    raw = (CAT + "85,19900101,,其他,Other\n"
           "8542.32.00.23-0,114/1/1,,測試,New\n"
           '85423200230,0990101,20241231,舊,"Old, test"\n').encode("utf-8-sig")
    report = audit_reference(raw, 5971)
    assert report["sha256"] == hashlib.sha256(raw).hexdigest()
    assert report["publisher"] == "經濟部國際貿易署"
    old, new = report["records"]
    assert old["start"] == "2010-01-01" and old["end"] == "2024-12-31"
    assert new["code"] == old["code"] == "85423200230"
    assert new["start"] == "2025-01-01" and new["end"] is None
    assert old["en"] == "Old, test"


@pytest.mark.parametrize("row", [
    "854232,1130101,1120101,記憶體,Memory", "854232,20250229,,記憶體,Memory",
    "854232,20250101,,舊,Old\n854232,20250102,,新,New", "854232,20250101,,缺欄",
])
def test_invalid_schedule(row):
    with pytest.raises(ValueError):
        audit_reference((CAT + row).encode(), 5971)


def test_world_controls_in_native_units():
    raw = (TOTAL + '114,1,"1,000",1000,0,1100,1050,50,-100,\n'
           '2025,02,10,*,0,9,8,0,1,\n').encode("cp950")
    report = audit_reference(raw, 6053, "cp950")
    assert report["scope"] == "all_goods_world_only"
    jan, feb = report["records"]
    assert jan["period"] == "2025-01" and jan["twd"]["balance"] == -100000
    assert jan["twd"]["exports"] == 1000000 and jan["twd"]["reexports"] == 0
    assert set(jan["residual_twd"].values()) == {0}
    assert feb["missing"] == {"domestic_exports": "*"}
    assert feb["residual_twd"] == {"exports": None, "imports": 1000, "balance": 0}
    with pytest.raises(AdapterFetchError):
        build_default_registry().create_adapter("trade_tw_customs").parse(raw)


@pytest.mark.parametrize("value", ["NaN", "inf", "-1", "1e8", '"1,23"'])
def test_invalid_gross_amounts(value):
    with pytest.raises(ValueError):
        audit_reference((TOTAL + f"2025,03,{value},0,0,0,0,0,0,").encode(), 6053)


def test_month_gaps_require_review_without_inventing_observations(tmp_path):
    file = tmp_path / "controls.csv"
    file.write_text(TOTAL + "113,12,0,0,0,0,0,0,0,\n114,02,0,0,0,0,0,0,0,", encoding="utf8")
    script = Path(__file__).resolve().parents[1] / "scripts" / "audit_taiwan.py"
    job = subprocess.run([sys.executable, str(script), "6053", str(file)], capture_output=True)
    assert job.returncode == 1
    result = json.loads(job.stdout)
    assert result["missing_months"] == ["2025-01"]
    assert len(result["records"]) == 2
