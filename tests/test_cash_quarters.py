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


def test_lam_combined_cash_purchases_are_never_plain_capex():
    from scripts.watch_financials import metric_coverage, snapshot
    from memory_intel.orchestration.context import LAM_PURCHASES, LAM_RESIDUAL

    payload = {"facts":{"us-gaap":{
        "RevenueFromContractWithCustomerExcludingAssessedTax":{"units":{"USD":series()}},
        "PaymentsToAcquireProductiveAssets":{"units":{"USD":series()}},
        "NetCashProvidedByUsedInOperatingActivities":{"units":{"USD":series((25, 50, 40, 80))}},
    }}}
    rows = parse_sec("Lam Research", payload, {})
    assert not any(r["metric"] in {"FCF", "Capex"} for r in rows)
    q = [r for r in rows if r["basis"] == "quarterly"]
    assert [r["value"] for r in q if r["metric"] == LAM_PURCHASES] == [10, 15, 15, 21]
    assert [r["value"] for r in q if r["metric"] == LAM_RESIDUAL] == [15, 10, -25, 19]
    metrics = metric_coverage(snapshot("Lam Research", payload), "Lam Research")["annual"]["metrics"]
    assert metrics["Capex"]["status"] == "missing"
    assert metrics[LAM_PURCHASES]["status"] == "matched"
    assert all(r["metric"] != LAM_PURCHASES for r in parse_sec("Applied Materials", payload, {}))


def test_both_equipment_purchase_definitions_remain_distinct():
    from memory_intel.orchestration.context import LAM_PURCHASES, LAM_RESIDUAL

    fields = {"PaymentsToAcquireProductiveAssets":{"units":{"USD":series()}},
              "PaymentsToAcquirePropertyPlantAndEquipment":{"units":{"USD":series((5, 10, 15, 20))}},
              "NetCashProvidedByUsedInOperatingActivities":{"units":{"USD":series((25, 50, 40, 80))}}}
    rows = parse_sec("Lam Research", {"facts":{"us-gaap":fields}}, {})
    annual = {r["metric"]:r["value"] for r in rows if r["basis"] == "annual"}
    assert annual["Capex"] == 20 and annual[LAM_PURCHASES] == 61
    assert annual["FCF"] == 60 and annual[LAM_RESIDUAL] == 19


def test_filing_controls_require_scope_dates_and_unique_evidence():
    from scripts.reconcile_financials import compare

    key = dict(company="A", metric="Capex", basis="annual", unit="USD", source="SEC",
               scope="consolidated", start="2024-01-01", period="2024-12-31")
    control = dict(key, reference="https://example.org/report", expected="1000", precision="10")
    fact = dict(key, filing="FY", value=1001)

    def audit(*rows):
        return compare(dict(financials=rows, vintage="v1"), [control])["rows"][0]["status"]

    assert audit(fact) == "matched"
    assert audit(dict(fact, value=1006)) == "mismatch"
    assert audit(dict(fact, scope="segment")) == "missing"
    assert audit(dict(fact, unit="EUR")) == "missing"
    assert audit(dict(fact, start="2024-01-02")) == "missing"
    assert audit(dict(fact, filing=None)) == "unverified"
    assert audit(fact, fact) == "ambiguous"
    control.update(expected="0", precision="0")
    assert audit(dict(fact, value=0)) == "matched"
    assert audit(dict(fact, value=None)) == "missing"
    for checks in ([], [control,control], [dict(control, precision="-1")]):
        with pytest.raises(ValueError):
            compare(dict(financials=[fact], vintage="v1"), checks)
