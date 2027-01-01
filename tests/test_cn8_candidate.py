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
