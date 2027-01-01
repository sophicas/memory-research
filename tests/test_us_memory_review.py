import json

import pytest

from scripts.review_us_memory import FIELDS, controls


def table(*rows):
    return json.dumps([[*FIELDS, "time"], *rows]).encode()


def test_census_zero_and_missing_are_distinct():
    row = ["854232", "4270", "FRANCE", "0", "42", "2019-08"]
    current, = controls(table(row), "2019-08", {("4270", "FR"): 42})
    assert current["monthly"] == current["delta"] == 0
    row[3] = None
    current, = controls(table(row), "2019-08", {("4270", "DE"): 42})
    assert current["monthly"] is current["delta"] is None
    row[-1] = "2020-01"
    current, = controls(table(row), "2020-01", {("4270", "FR"): 100})
    assert current["delta"] == 42 and current["monthly"] is None


def test_census_rejects_duplicate_and_mismatched_dimensions():
    row = ["854232", "4270", "FRANCE", "0", "9", "2019-08"]
    for raw in (b"", table(row, row), table(row[:-1]), table(["847330", *row[1:]]),
                table([*row[:-1], "2019-09"]), table([*row[:3], "-1", *row[4:]])):
        with pytest.raises(ValueError):
            controls(raw, "2019-08", {})


def test_echoed_product_predicate_must_match():
    header = [*FIELDS, "time", "E_COMMODITY"]
    row = ["854232", "4270", "FRANCE", "0", "9", "2019-08", "854232"]
    assert controls(json.dumps([header, row]), "2019-08", {})[0]["monthly"] == 0
    row[0] = "847330"
    with pytest.raises(ValueError, match="Conflicting"):
        controls(json.dumps([header, row]), "2019-08", {})


def test_resume_with_baseline_but_publish_each_month_once():
    from scripts.review_us_memory import window

    assert window("2017", "06")[:2] == [("2017-05", False), ("2017-06", True)]
    assert len(window("2018", "01")) == 12
    with pytest.raises(ValueError):
        window("2018", "00")
