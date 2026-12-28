"""Shares of the reporting country's own bilateral declarations, never mirror sums."""
from collections import defaultdict


def summarize_routes(corridors, periods):
    totals = defaultdict(float)
    for (reporter, _, flow), row in corridors.items():
        totals[reporter, flow, "all"] += row["value_usd"]
        for month, amount in row.get("monthly", {}).items():
            totals[reporter, flow, month] += amount
    result = {}
    for key, row in corridors.items():
        reporter, _, flow = key
        total = totals[reporter, flow, "all"]
        series = []
        for period in periods:
            value = row.get("monthly", {}).get(period)
            denom = totals[reporter, flow, period]
            series.append(dict(period=period, usd=round(value,2) if value is not None else None,
                               share=round(100*value/denom,2) if denom and value is not None else None))
        result[key] = dict(share=round(100*row["value_usd"]/total,2) if total else None,
                           monthly=series, products={k:round(v,2) for k,v in row.get("products",{}).items()})
    return result
