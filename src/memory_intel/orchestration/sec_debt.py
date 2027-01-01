"""Build issuer-specific debt balances from complete, same-filing USD facts."""
from collections import defaultdict
from datetime import date
import math


# Microsoft FY26 Note 10 and balance sheet report the full debt carrying value
# without a separate short-term line. Never extrapolate this exception.
_MSFT_NO_SEPARATE_LINE = {
    ("0001193125-26-323660", "2026-06-30"),
    ("0001193125-26-323660", "2025-06-30"),
}
_LEASE = "LongTermDebtAndFinanceLeaseObligations"
_LT = "LongTermDebt"
_SHORT = "ShortTermBorrowings"


def _components(company, values, accession, end):
    if any(len(amounts) != 1 for amounts in values.values()):
        return
    amounts = {tag: next(iter(v)) for tag, v in values.items()}
    if any(not math.isfinite(x) or x < 0 for x in amounts.values()):
        return
    prefix = _LEASE if company == "Micron" else _LT
    parts = [prefix + "Current", prefix + "Noncurrent"]
    if not all(tag in amounts for tag in parts):
        return
    subtotal = sum(amounts[tag] for tag in parts)
    if prefix in amounts and amounts[prefix] != subtotal:
        return
    # These reviewed statements show the full balance in the debt note.
    # Elsewhere require an explicit short-term observation, even for zero.
    reviewed = ((accession, end) in _MSFT_NO_SEPARATE_LINE if company == "Microsoft" else
                accession == "0000723125-26-000023" and end in {"2026-09-03", "2025-08-28"})
    if _SHORT in amounts:
        if reviewed and amounts[_SHORT] != 0:
            return
        parts.append(_SHORT)
    elif not reviewed or prefix not in amounts:
        return
    return {tag: amounts[tag] for tag in parts}


def debt_facts(company, facts, meta):
    if company not in {"Microsoft", "Micron"}:
        return []
    prefix = _LEASE if company == "Micron" else _LT
    filings = defaultdict(lambda: defaultdict(set))
    for tag in (prefix, prefix + "Current", prefix + "Noncurrent", _SHORT):
        for row in facts.get(tag, {}).get("units", {}).get("USD", []):
            form = row.get("form")
            if form not in {"10-K", "10-K/A", "10-Q", "10-Q/A"} or row.get("start"):
                continue
            annual = form.startswith("10-K")
            if row.get("fp") not in ({"FY"} if annual else {"Q1", "Q2", "Q3"}):
                continue
            end, filed, accession = row.get("end"), row.get("filed"), row.get("accn")
            if not end or not filed or not accession or date.fromisoformat(filed) < date.fromisoformat(end):
                continue
            basis = "annual" if annual else "quarterly"
            value = row.get("val")
            filings[basis, end, filed, accession, form][tag].add(
                value if type(value) in (int, float) else math.nan)
    periods = defaultdict(list)
    for (basis, end, filed, accession, form), values in sorted(filings.items()):
        parts = _components(company, values, accession, end)
        periods[basis, end].append(dict(filing=accession, source_date=filed, form=form,
                                       debt_inputs=parts, value=sum(parts.values()) if parts else None))
    result = []
    for (basis, end), versions in periods.items():
        # A partial later comparative must not silently inherit an older balance.
        if versions[-1]["value"] is None:
            continue
        result.append(dict(meta, **versions[-1], company=company, metric="Total debt", unit="USD",
                           basis=basis, period=end, start=None, scope="consolidated issuer results",
                           calculated=True, includes_finance_leases=company == "Micron",
                           prior_filings=[v for v in versions[:-1] if v["value"] is not None]))
    return result
