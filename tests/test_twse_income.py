import pytest

from memory_intel.orchestration.context import parse_twse
from memory_intel.orchestration.disclosures import merge_financials
from memory_intel.orchestration.twse import canonical_income, income_records


META = dict(retrieved="2026-11-20", vintage="v20261120_000000")
ROW = {"公司代號": "2337", "年度": "115", "季別": "03", "出表日期": "1151115",
       "營業收入": "12,345", "營業毛利（毛損）": "-42", "營業利益（損失）": "0", "本期淨利（淨損）": "--"}


def test_context_matches_exchange_and_keeps_units_and_basis():
    context = parse_twse([ROW], META)
    disclosure = list(income_records([ROW], META["retrieved"]))
    assert merge_financials(context, disclosure) == disclosure
    assert [r["value"] for r in context] == [12345000, -42000, 0]
    assert all((r["company_id"], r["period"], r["basis"], r["unit"], r["source_date"]) ==
               ("TW:2337", "2026-09-30", "ytd", "TWD", "2026-11-15") for r in context)
    annual = parse_twse([{**ROW, "年度": 2026, "季別": 4}], META)[0]
    assert (annual["period"], annual["basis"]) == ("2026-12-31", "annual")
    assert parse_twse([{**ROW, "公司代號": "8299"}], META) == []
    with pytest.raises(ValueError):
        parse_twse([{**ROW, "季別": 5}], META)


@pytest.mark.parametrize("name,code", [("旺宏", "2337"), ("華邦電", "2344"), ("南亞科", "2408")])
def test_legacy_twse_revenue_merges_only_agreeing_facts(name, code):
    old = dict(**META, company=name, period="2026 Q3", metric="Revenue (YTD)",
               source="filings_tw_mops", unit="TWD thousands", value=12345)
    new = next(income_records([{**ROW, "公司代號": code}], META["retrieved"]))
    assert merge_financials([old], [new]) == [new]
    assert canonical_income(old)["value"] == new["value"]
    assert old["value"] == 12345
    assert canonical_income(dict(old, company="unknown"))["unit"] == "TWD thousands"
    assert len(merge_financials([old], [dict(new, scope="segment")])) == 2
    assert len(merge_financials([old], [dict(new, value=0)])) == 2
    assert len(merge_financials([old], [dict(new, currency="USD")])) == 2


def test_context_endpoint_joins_legacy_twse_without_overwriting_vintage(tmp_path):
    import json
    from pathlib import Path
    from fastapi.testclient import TestClient
    from memory_intel.api.app import create_app

    data = tmp_path / "data"
    context = data / "context"
    context.mkdir(parents=True)
    (context / "active.txt").write_text(META["vintage"])
    old = dict(**META, company="旺宏", period="2026 Q3", metric="Revenue (YTD)",
               source="filings_tw_mops", unit="TWD thousands", value=12345)
    path = context / (META["vintage"] + ".json")
    path.write_text(json.dumps(dict(financials=[old], series=[], policy=[], unavailable=[])))
    folder = data / "disclosures"
    folder.mkdir()
    facts = list(income_records([ROW], META["retrieved"]))
    (folder / "active.json").write_text(json.dumps(dict(schema_version=1, vintage="v",
        data_label="REAL_PARTIAL", records=facts, coverage=[])))
    with TestClient(create_app(repo_root=Path(__file__).resolve().parents[1],
                               data_dir=data, backups_dir=tmp_path / "backups")) as client:
        result = client.get("/api/context").raise_for_status().json()
    # Only a reported zero is currency-independent without FX observations.
    assert result["financials"] == [dict(f, usd=0) if f["value"] == 0 else f for f in facts]
    assert json.loads(path.read_text())["financials"] == [old]
