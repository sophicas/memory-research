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
