import json

import pytest

from scripts.review_sg import build_default_registry, sample, summarize


def fixture(rows, more=False):
    return json.dumps({"Data": dict(id="T010001", unitMeasurement="Thousand Dollars",
                                   rows=rows, isMore=more, nextCursor="two")}).encode()


def test_scoped_search_and_continuation():
    adapter = build_default_registry().create_adapter("trade_sg_singstat")

    def get(url, params, headers):
        assert params["search"] == "854232" and params["searchoption"] == "begins with"
        second = "cursor" in params
        return fixture([dict(period="2025 Jan", hs6Products="854232 - Memory",
                             market="World" if second else "China", tradeType="Merchandise Imports",
                             value=None if second else "0")], not second)

    rows, hashes = sample(adapter, get, "2025-01", "854232")
    assert len(hashes) == 2
    assert summarize(rows)["counts"] == {"MERCHANDISE IMPORTS/HS6/bilateral/reported": 1,
                                         "MERCHANDISE IMPORTS/HS6/world/missing": 1}
    with pytest.raises(ValueError, match="Duplicate"):
        summarize(rows + rows)
    with pytest.raises(ValueError, match="page limit"):
        sample(adapter, get, "2025-01", "854232", 1)
    with pytest.raises(ValueError, match="six-digit"):
        adapter.build_request(search_hs6="8542")


def test_unfiltered_response_is_rejected():
    adapter = build_default_registry().create_adapter("trade_sg_singstat")
    with pytest.raises(ValueError, match="unfiltered"):
        sample(adapter, lambda *_: fixture([dict(hs6Products="100100")]), "2025-01", "854232")
