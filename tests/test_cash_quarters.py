"""Standalone cash flows from SEC cumulative evidence."""
import pytest

from memory_intel.orchestration.context import parse_sec


def series(values=(10, 25, 40, 61)):
    return [dict(form="10-K" if fp == "FY" else "10-Q", fp=fp, fy=2025, start="2024-10-01",
                 end=end, accn=fp, filed=filed, val=value)
            for (fp, end, filed), value in zip([
                ("Q1", "2024-12-31", "2025-02-01"), ("Q2", "2025-03-31", "2025-05-01"),
                ("Q3", "2025-06-30", "2025-08-01"), ("FY", "2025-09-30", "2025-11-01")], values)]


def parse(capex, operating=None):
    fields = {"PaymentsToAcquirePropertyPlantAndEquipment": {"units": {"USD": capex}},
              "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": operating or []}}}
    rows = parse_sec("Microsoft", {"facts": {"us-gaap": fields}}, {})
    quarters = [r for r in rows if r["basis"] == "quarterly"]
    index = {(r["metric"], r["period"]): r for r in quarters}
    assert len(index) == len(quarters)
    return index


def test_noncalendar_issuer_cash_flow_bridge():
    q = parse(series()[::-1], series((25, 50, 40, 80)))
    assert len(q) == 12
    assert [q["Capex", r["end"]]["value"] for r in series()] == [10, 15, 15, 21]
    assert [q["FCF", r["end"]]["value"] for r in series()] == [15, 10, -25, 19]
    assert q["FCF", "2025-09-30"]["input_filings"] == ["FY", "Q3"]
    row = q["Capex", "2025-03-31"]
    assert row["start"] == "2025-01-01" and row["calculated"]
    assert [r["value"] for r in row["cumulative_inputs"]] == [25, 10]


@pytest.mark.parametrize("patch", [
    {"start": "2024-10-02"}, {"fy": 2026}, {"filed": "2024-12-01"}, {"fp": "Q3"},
    {"accn": "Q1"}, {"filed": None}, {"val": 9}, {"end": "2025-03-01"}])
def test_unsafe_differences_are_absent(patch):
    rows = series()[:2]
    rows[1].update(patch)
    assert len(parse(rows)) == 1


def test_amended_comparatives_and_missing_intervals():
    rows = series()
    amended = dict(rows[1], filed="2025-06-01", accn="Q2A", form="10-Q/A", val=26)
    assert len(parse(rows + [amended])) == 2
    assert len(parse(rows[::2])) == 1
    assert len(parse(rows + [dict(amended, val=25)])) == 4
    assert parse(series((10, 10)))["Capex", "2025-03-31"]["value"] == 0


def test_explicit_quarter_wins_and_mixed_fcf_is_absent():
    rows = series()
    direct = dict(rows[-1], start="2025-07-01", val=20)
    q = parse(rows + [direct], series())
    assert q["Capex", direct["end"]]["value"] == 20
    assert "calculated" not in q["Capex", direct["end"]]
    assert ("FCF", direct["end"]) not in q
    rows[1]["accn"] = "different"
    assert ("FCF", "2025-06-30") not in parse(rows, series())
