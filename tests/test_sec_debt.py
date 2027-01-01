import pytest

from memory_intel.orchestration.context import parse_sec
from scripts.watch_financials import snapshot, metric_coverage


def payload(amounts, *, end="2026-06-30", accession="0001193125-26-323660", **overrides):
    row = dict(form="10-K", end=end, fp="FY", accn=accession, filed="2026-10-20")
    row.update(overrides)
    return {"facts": {"us-gaap": {tag: {"units": {"USD": [dict(row, val=val)]}}
                                 for tag, val in amounts.items()}}}


def debt(data, company="Microsoft"):
    return [r for r in parse_sec(company, data, {}) if r["metric"] == "Total debt"]


def microsoft():
    return dict(LongTermDebtCurrent=9227, LongTermDebtNoncurrent=31067, LongTermDebt=40294)


def test_microsoft_carrying_amount_and_watch():
    data = payload(microsoft())
    row, = debt(data)
    assert row["value"] == 40294 and row["calculated"] and not row["includes_finance_leases"]
    assert sum(row["debt_inputs"].values()) == row["value"]
    data["facts"]["us-gaap"].update(payload(
        {"RevenueFromContractWithCustomerExcludingAssessedTax": 100},
        start="2025-07-01")["facts"]["us-gaap"])
    facts = snapshot("Microsoft", data)
    assert metric_coverage(facts, "Microsoft")["annual"]["metrics"]["Total debt"]["observed"] == 1
    assert not debt(data, "Alphabet")


def test_micron_includes_leases_once():
    data = payload(dict(LongTermDebtAndFinanceLeaseObligationsCurrent=491,
                        LongTermDebtAndFinanceLeaseObligationsNoncurrent=4688,
                        LongTermDebtAndFinanceLeaseObligations=5179,
                        FinanceLeaseLiability=2387), end="2026-09-03", accession="0000723125-26-000023")
    row, = debt(data, "Micron")
    assert row["value"] == 5179 and row["includes_finance_leases"]


@pytest.mark.parametrize("change", [dict(accn="other"), dict(end="2025-06-30"),
                                    dict(filed="2026-07-01"), dict(val=-2), dict(val=9228),
                                    dict(start="2026-01-01"), dict(val=float("nan"))])
def test_incomplete_or_contradictory_balance_is_not_total_debt(change):
    data = payload(microsoft())
    data["facts"]["us-gaap"]["LongTermDebtCurrent"]["units"]["USD"][0].update(change)
    assert not debt(data)


def test_short_term_cannot_be_assumed_zero_from_long_term_subtotal():
    amounts = dict(LongTermDebtCurrent=2249, LongTermDebtNoncurrent=42688, LongTermDebt=44937)
    args = dict(end="2024-06-30", accession="older")
    assert not debt(payload(amounts, **args))
    for short in (0, 6693):
        row, = debt(payload(dict(amounts, ShortTermBorrowings=short), **args))
        assert row["value"] == 44937 + short
    assert not debt(payload(dict(microsoft(), ShortTermBorrowings=5)))


def test_latest_incomplete_filing_does_not_mix_with_earlier_components():
    data = payload(microsoft())
    entries = data["facts"]["us-gaap"]["LongTermDebtCurrent"]["units"]["USD"]
    entries.append(dict(entries[0], accn="later", filed="2026-10-22"))
    assert not debt(data)


def test_balance_sheet_controls_require_a_single_date_and_verified_scope():
    from scripts.reconcile_financials import compare

    row, = debt(payload(microsoft()))
    row["source"] = "SEC"
    check = dict(row, start="", leases="false", reference="https://example.org/10k",
                 expected="40294", precision="0")
    def audit(**changes):
        return compare(dict(vintage="test", financials=[dict(row, **changes)]), [check])["rows"][0]["status"]

    assert audit() == "matched"
    assert audit(includes_finance_leases=True) == "scope_mismatch"
    assert audit(filing="other") == "filing_mismatch"
    assert audit(debt_inputs={}) == "unverified"
    check["start"] = "2025-07-01"
    with pytest.raises(ValueError):
        audit()
    check.update(start="", metric="Revenue")
    with pytest.raises(ValueError):
        audit()
