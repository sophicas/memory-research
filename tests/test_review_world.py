import json

import pytest

from scripts.review_world import build_default_registry, census_total, compare, diagnose


@pytest.mark.parametrize("value,world,status", [
    (None, 100, "bilateral_unavailable"), (0, None, "world_unavailable"),
    (0, 0, "both_zero"), (1, 0, "zero_world_mismatch"),
    (99, 100, "within_tolerance"), (101, 100, "within_tolerance"), (102, 100, "outside_tolerance"),
])
def test_comparison(value, world, status):
    assert compare(value, world)[0] == status


def test_aggregate_is_independent_of_bilateral_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("US_CENSUS_API_KEY", "mock-secret")
    registry = build_default_registry()

    def get(url, params, headers):
        fields = params["get"].split(",")
        code = fields[0]
        if "CTY_CODE" in fields:
            assert params[code] == "854232*"
            rows = [["8542320051", "Memory", country, name, amount] +
                    ([amount] if "GEN_CIF_MO" in fields else []) + ["2026-10"]
                    for country, name, amount in [("5880", "JAPAN", "10000"), ("X", "REGION", "2000")]]
        else:
            assert "CTY_NAME" not in fields and params[code] == "854232"
            rows = [["854232", "12500", "2026-10"]]
        return json.dumps([fields + ["time"], *rows]).encode()

    report = diagnose(tmp_path, registry, get, "US", "2026-10", ("854232",))
    assert report["excluded"] == [dict(code="X", label="REGION", rows=2)]
    assert len(report["comparisons"]) == 2
    assert all(c["difference_pct"] == -20 and c["status"] == "outside_tolerance"
               for c in report["comparisons"])
    assert not any(v in json.dumps(report) for v in ("mock-secret", "12500", "10000"))


def test_aggregate_rejects_other_month_and_ambiguous_totals(monkeypatch):
    monkeypatch.setenv("US_CENSUS_API_KEY", "mock-secret")
    adapter = build_default_registry().create_adapter("trade_us_census")
    row = ["854232", "10", "2026-09"]
    for rows in ([row], [row, row]):
        raw = json.dumps([["I_COMMODITY", "GEN_VAL_MO", "time"], *rows]).encode()
        with pytest.raises(ValueError):
            census_total(adapter, lambda *_: raw, "2026-10", "import", "854232")
    assert census_total(adapter, lambda *_: b"", "2026-10", "import", "854232") is None
