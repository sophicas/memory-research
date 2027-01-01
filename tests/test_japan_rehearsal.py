import json
from decimal import Decimal

import pytest

from scripts.rehearse_japan import build_month, compare_routes, verify_fx


def test_quotes_independent_of_period_order():
    def check(dates, values):
        raw = {"RESULTSET": [dict(SERIES_CODE="FXERM07", FREQUENCY="M",
                                  VALUES=dict(SURVEY_DATES=dates, VALUES=values))]}
        return verify_fx(json.dumps(raw), {("2007-01", "JPY"): .01, ("2007-02", "JPY"): .008},
                         ["2007-01", "2007-02"])
    assert check([200702, 200701], [125, 100])["2007-02"] == 125
    for periods, values in [([200702, 200701], [100, 125]), ([200701, 200701], [100, 100]),
                            ([200701], [100]), ([200701], [100, 125])]:
        with pytest.raises(ValueError):
            check(periods, values)


def test_japan_extension_keeps_group_separate_and_rechecks_archived_rates():
    row = dict(month="2007-01", reporter="JP", currency="JPY", source_id="trade_jp_estat",
               native_code="854232911", native_label="", flow="export", usd_per_jpy=.01,
               amount=1000, usd=10, partner_name="United States", partner_native="50304", valuation="FOB")
    rows = [row, dict(row, flow="import", native_code="854232031", amount=0, usd=0, valuation="CIF"),
            dict(row, partner_name="622_米領オセアニア", partner_native="50622")]
    def build():
        return build_month("2007-01", rows, {("2007-01", "JPY"): .01}, Decimal(100))
    panel, detail, grouped = build()
    assert len(panel) == 2 and len(grouped) == 1
    assert {r["label"] for r in detail} == {"DRAM", "Flash"}
    row["usd_per_jpy"] = .02
    with pytest.raises(ValueError):
        build()


def test_route_comparison_preserves_existing_exports_and_records_reported_zero():
    key = ("2007-01", "JP", "US")
    reverse = ("2007-01", "US", "JP")
    old = {key: ("import", 80, "HS2007"), reverse: ("export", 10, "HS2007")}
    new = dict(old)
    new[key] = ("export", 0, "HS2007")
    rows = [dict(month="2007-01", partner="US", flow=f, usd=0, revision="HS2007")
            for f in ("import", "export")]
    assert compare_routes(old, new, rows)["positive_to_zero"] == 1
    with pytest.raises(ValueError):
        compare_routes(old, old, rows)
