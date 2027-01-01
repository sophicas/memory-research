"""Audit comparable financial periods without summing overlapping sources."""
from collections import defaultdict
import math

from memory_intel.financial_fx import window
from .context import SEC_ISSUERS
from .twse import TWSE_COMPANIES, canonical_income

REQUIRED = ("Kioxia", "Samsung Electronics", "SK hynix", "Micron", "Western Digital", "Sandisk")
ISSUERS = sorted(set(REQUIRED) | {name for _, name in SEC_ISSUERS}
                 | {name for name, _ in TWSE_COMPANIES.values()})
ALIASES = {name.casefold(): name for name in ISSUERS}
ALIASES.update({"micron technology": "Micron", "kioxia holdings": "Kioxia",
                "samsung": "Samsung Electronics"})
FLOWS = ("Revenue", "Gross profit", "Operating income", "Net income", "Capex",
         "Operating cash flow", "FCF", "R&D")
STOCKS = ("Inventory", "Cash", "Total debt")
BASES = ("annual", "quarterly", "ytd", "month", "instant")


def _period(row, basis):
    if not row.get("start") and row["unit"] not in ("KRW", "JPY", "TWD"):
        raise ValueError("No verified fiscal start")
    start, end, method = window(row)
    if method != "average" or start > end:
        raise ValueError("Invalid flow interval")
    days = (end - start).days + 1
    if basis == "quarterly" and not 75 <= days <= 105:
        raise ValueError("Quarter duration")
    if basis == "annual" and not 350 <= days <= 380:
        raise ValueError("Year duration")
    return start, end


def _summarize(groups):
    """Measure gaps inside each source and scope. Never bridge different series."""
    result = []
    for (source, scope, unit, basis), periods in sorted(groups.items()):
        ordered = sorted(periods)
        gaps = []
        overlaps = []
        if basis in ("annual", "quarterly", "month"):
            for (_, previous), (start, end) in zip(ordered, ordered[1:]):
                delta = (start - previous).days - 1
                if delta:
                    (gaps if delta > 0 else overlaps).append(
                        dict(previous_end=previous.isoformat(), next_start=start.isoformat(), days=abs(delta)))
        conflicts = [end.isoformat() for (_, end), values in sorted(periods.items()) if len(values) > 1]
        result.append(dict(source=source, scope=scope, unit=unit, basis=basis,
                           first_end=ordered[0][1].isoformat(), last_end=ordered[-1][1].isoformat(),
                           intervals=len(ordered), conflicts=conflicts, gaps=gaps, overlaps=overlaps))
    return result


def company_coverage(rows):
    """Presence, time continuity and period-matched metrics are separate checks."""
    present, unknown = set(), set()
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(set)))
    invalid = defaultdict(int)
    for raw in rows:
        row = canonical_income(raw)
        name = str(row.get("company") or "").strip()
        company = ALIASES.get(name.casefold())
        if not company:
            unknown.add(name)
            continue
        value = row.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            invalid[company] += 1
            continue
        metric, unit = row.get("metric"), row.get("unit")
        source = row.get("source")
        if not source or not unit or not metric or not row.get("period"):
            invalid[company] += 1
            continue
        present.add(company)
        basis = row.get("basis")
        if basis == "quarter":
            basis = "quarterly"
        if basis not in BASES or metric not in FLOWS + STOCKS:
            continue
        if unit not in {"JPY", "TWD", "KRW", "USD", "EUR"}:
            invalid[company] += 1
            continue
        try:
            if metric in STOCKS:
                end = window(row)[1]
                start, basis = None, "instant"
            elif basis == "instant":
                raise ValueError("Flow reported as stock")
            else:
                start, end = _period(row, basis)
        except (TypeError, ValueError, KeyError, OverflowError):
            invalid[company] += 1
            continue
        scope = row.get("scope") or "unspecified"
        groups[company, metric][source, scope, unit, basis][start, end].add(value)

    issuers = {}
    for company in ISSUERS:
        summaries = {metric: _summarize(groups[company, metric]) for metric in FLOWS + STOCKS}
        missing = []
        for (source, scope, unit, basis), periods in sorted(groups[company, "Revenue"].items()):
            if basis not in ("annual", "quarterly"):
                continue
            for start, end in sorted(periods):
                absent = []
                for metric in FLOWS + STOCKS:
                    stock = metric in STOCKS
                    key = (source, scope, unit, "instant" if stock else basis)
                    dates = (None if stock else start, end)
                    matches = groups[company, metric].get(key, {}).get(dates, set())
                    if len(matches) != 1:
                        absent.append(metric)
                if absent:
                    missing.append(dict(source=source, scope=scope, unit=unit, basis=basis,
                                        start=start.isoformat(), end=end.isoformat(), missing_or_conflicting=absent))
        issuers[company] = dict(present=company in present, invalid=invalid[company],
            no_revenue_bases=[b for b in ("annual", "quarterly") if not any(
                s["basis"] == b and s["intervals"] > len(s["conflicts"]) for s in summaries["Revenue"])],
            metrics=summaries, incomplete_intervals=missing)
    return dict(issuers=issuers, unknown=sorted(unknown), absent=sorted(set(ISSUERS) - present),
                missing_required=sorted(set(REQUIRED) - present))
