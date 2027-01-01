import json

import pytest

from scripts.review_hk import build_default_registry, compare, query, review


def payload(rows):
    return json.dumps(dict(header=dict(status=dict(code=0), count=dict(noOfRecords=len(rows))),
                           dataSet=rows)).encode()


def test_partner_dimension_and_world_are_separate():
    adapter = build_default_registry().create_adapter("trade_hk_csd")
    calls = []

    def get(url, params, headers):
        calls.append(params)
        axis = "co" if params["ttype"] == "1" else "cc"
        assert ("cc" if axis == "co" else "co") not in params
        base = dict(period="202501", freq="M", ttype=params["ttype"], code="854232",
                    sv="VCm", unitEN="HK$ '000")
        if axis in params:
            assert params[axis] == "ALL" and params[axis + "class"] == "C"
            return payload([dict(base, figure=n, **{axis: p})
                            for p, n in [("CN", "10"), ("FM", "2"), ("XF", "0")]])
        return payload([dict(base, figure="12")])

    rows = list(review(adapter, get, "202501", "202502", "854232", {("2025-01", "HKD"): .13}))
    assert len(calls) == 6 and [r["mode"] for r in rows[::2]] == ["1", "2", "3"]
    assert all(r["status"] == "exact" and r["numeric"] == 3 and r["groups"] == ["FM", "XF"]
               and r["fx"] for r in rows[::2])
    assert all(r["status"] == "incomplete" and not r["fx"] for r in rows[1::2])


def test_missing_suppressed_and_zero():
    assert compare({}, 0) == compare({"CN": None}, 0) == "incomplete"
    assert compare({"CN": 0}, 0) == "exact"
    assert compare({"CN": 1}, 0) == "outside_tolerance"
    assert compare({"CN": 99}, 100) == "within_one_percent"


def test_reject_duplicate_origins_and_wrong_units():
    adapter = build_default_registry().create_adapter("trade_hk_csd")
    base = dict(period="202501", freq="M", ttype="1", code="854232", co="TW",
                sv="VCm", unitEN="HK$'000", figure="0")
    for rows in ([base, base], [dict(base, unitEN="HK$ million")], [dict(base, figure="inf")]):
        with pytest.raises(ValueError):
            query(adapter, lambda *_: payload(rows), "202501", "202501", "1", "854232", False)


def test_missing_unit_is_never_inferred_for_numeric_rows():
    from memory_intel.ingestion.errors import AdapterFetchError

    adapter = build_default_registry().create_adapter("trade_hk_csd")
    base = dict(period="202501", freq="M", ttype="1", code="854232", co="TW", sv="VCm")
    result, _ = query(adapter, lambda *_: payload([base]), "202501", "202501", "1", "854232", False)
    assert result["202501"]["TW"] is None
    with pytest.raises(AdapterFetchError, match="unitEN"):
        query(adapter, lambda *_: payload([dict(base, figure="0")]), "202501", "202501", "1", "854232", False)


def test_self_origin_is_only_counted_in_world_control():
    from scripts.review_hk import grouped
    assert all(grouped(code) for code in ("HK", "FM", "XA", "XX", "999"))
    assert not grouped("TW")
    assert compare({"HK": 4, "TW": 6}, 10) == "exact"


def test_official_nil_and_threshold_notes_are_distinct_from_zero():
    adapter = build_default_registry().create_adapter("trade_hk_csd")
    base = dict(period="202501", freq="M", ttype="1", code="854232", sv="VCm")
    rows = [dict(base, co="CN", figure="-", cellfootnoteEN=["- Nil record for value"]),
            dict(base, co="TW", figure="0", unitEN="HK$ '000",
                 cellfootnoteEN=["@T Value less than HK$ 500"]),
            dict(base, co="US", figure="100", unitEN="HK$ '000")]
    data, _ = query(adapter, lambda *_: payload(rows), "202501", "202501", "1", "854232", False)
    assert data["202501"] == {"CN": "nil", "TW": "below_500", "US": 100000}
    assert compare(data["202501"], 100000) == "bounded_within_one_percent"
    assert compare({"CN": "nil"}, "nil") == "nil_only"
    assert compare({"CN": "nil"}, 0) == "incomplete"
    assert compare({"CN": "below_500", "US": 1000}, 1000) == "threshold_review"
