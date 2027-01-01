import json

import pytest

from scripts.review_eu_memory import inspect_imports, rates


@pytest.mark.parametrize("parent,child,status", [
    (12, 12, "equal"), (12, 0, "partial"), (12, 13, "exceeds"),
    (0, 0, "equal"), (0, None, "no_detail"), (None, 9, "parent_missing"),
    (None, None, "no_values"),
])
def test_preserve_missing_and_zero(parent, child, status):
    def get(query):
        assert query["partner"] == ["JP"] and query["flow"] == ["1"]
        products = list(reversed(query["product"]))
        dims = {**query, "product": products}
        cells = {"854232": parent, "85423261": child}
        return json.dumps(dict(id=list(dims), size=list(map(len, dims.values())),
                               dimension={k: {"category": {"index": v}} for k,v in dims.items()},
                               value=[cells.get(code) for code in products],
                               status={"0": "p"})).encode()

    row, = inspect_imports(get, "JP", ["2019-01"], {"2019-01": 1.2}, ["FR"])["rows"]
    assert row["status"] == status
    assert row["flags"] == ["p"]
    assert row["children_eur"] == ({} if child is None else {"85423261": child})
    assert row["parent_usd"] == (None if parent is None else parent * 1.2)


def test_ecb_requires_exact_month_and_quote():
    header = b"TIME_PERIOD,OBS_VALUE,FREQ,CURRENCY,CURRENCY_DENOM\n"
    row = b"2019-01,1.2,M,USD,EUR\n"
    assert rates(header + row, ["2019-01"]) == {"2019-01": 1.2}
    for bad in [row + row, row.replace(b"1.2", b"nan"), row.replace(b"USD,EUR", b"EUR,USD"),
                row.replace(b"2019-01", b"2019-02")]:
        with pytest.raises(ValueError):
            rates(header + bad, ["2019-01"])


def test_pre_2017_memory_classification_is_separate():
    def get(query):
        products = query["product"]
        assert "85423210" in products
        assert not {"85423211", "85423219"}.intersection(products)
        return json.dumps(dict(id=list(query), size=list(map(len, query.values())),
                               dimension={k: {"category": {"index": v}} for k,v in query.items()},
                               value={"0": 8, str(products.index("85423210")): 8})).encode()

    row, = inspect_imports(get, "US", ["2016-12"], {"2016-12": 1.2}, ["CZ"])["rows"]
    assert row["children_eur"] == {"85423210": 8} and row["status"] == "equal"
    with pytest.raises(ValueError, match="one CN year"):
        inspect_imports(get, "US", ["2016-12", "2017-01"], {}, ["CZ"])
