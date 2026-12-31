import json

import pytest

from scripts.review_comext_gaps import review
from scripts.watch_publications import compare


def run(value, status=None, control=5, omit=False):
    months = ["2026-01", "2026-02"]
    reporters = ["CY", "DE"]
    state, _ = compare({}, {"DE/export/2026-01": {("US", "854232"): 5.0}}, months, reporters)

    def get(query):
        assert query["flow"] == ["2"] and query["time"] == ["2026-01"]
        axes = dict(partner=["US"], **query)
        axes["reporter"] = {"CY": 1, "DE": 0} if not omit else ["DE"]
        return json.dumps(dict(id=list(axes), size=list(map(len, axes.values())),
                               dimension={k: {"category": {"index": v}} for k, v in axes.items()},
                               value={"0": control} if value is None else [control, value],
                               status={} if not status else {"1": status})).encode()

    rows = review(state, months, get, ["854232"], reporters)
    assert sum(r["status"] == "no_reporting_control" for r in rows) == 6
    return next(r for r in rows if r.get("control"))


def test_controlled_missing_values_and_zero():
    assert run(None)["status"] == "source_empty"
    assert run(0)["status"] == "value_found"
    assert run(None, "c")["flags"] == ["c"]
    assert run(0, ":")["status"] == "flagged_without_value"
    assert run(None, control=6)["status"] == "control_mismatch"


def test_incomplete_response_cannot_confirm_a_gap():
    with pytest.raises(ValueError, match="axes"):
        run(None, omit=True)


@pytest.mark.parametrize("flow,reverse,num", [("export", "import", "1"), ("import", "export", "2")])
def test_mirror_scope_and_direction(flow, reverse, num):
    from scripts.review_comext_gaps import mirror_counts, mirror_review

    month = "2026-01"
    reporters = ["GR", "CY", "DE", "MT", "AT", "IT", "NL"]
    code = "848620"
    rows = {
        "GR": {"GR": 10}, "CY": {"EL": 1}, "DE": {"GR": 0}, "AT": {"US": 10},
        "IT": {"GR": 4, "EL": 4}, "NL": {"GR": 7},
    }
    slots = {f"{code}/{r}/{reverse}/{month}": {(p, code): float(v) for p, v in vals.items()}
             for r, vals in rows.items()}
    state, _ = compare({}, slots, [month], reporters, code)
    rows["NL"]["GR"] = 8

    def get(query):
        assert query["flow"] == [num]
        axes = dict(**query, partner=["GR", "EL", "US"])
        values = [rows.get(r, {}).get(p) for r in reporters for p in axes["partner"]]
        return json.dumps(dict(id=list(axes), size=list(map(len, axes.values())),
                               dimension={k: {"category": {"index": v}} for k, v in axes.items()},
                               value=values)).encode()

    gap = dict(hs6=code, reporter="GR", month=month, flow=flow, status="source_empty")
    skipped = dict(gap, status="no_reporting_control")
    results = [gap, skipped]
    evidence = mirror_review(results, state, get, reporters)
    assert len(evidence) == 1 and "eu_mirror" not in skipped
    assert gap["status"] == "source_empty" and gap["eu_mirror"]["flow"] == reverse
    assert gap["eu_mirror"]["reporters"] == {
        "reported_positive": ["CY"], "reported_zero": ["DE"], "partner_unobserved": ["AT"],
        "reporter_unobserved": ["MT"], "ambiguous_alias": ["IT"], "comparison_changed": ["NL"]}
    assert mirror_counts(results)["gaps_with_positive_mirror"] == 1
