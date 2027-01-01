"""Financial display conversions from Federal Reserve H.10 via FRED."""
import calendar
import csv
from datetime import date, timedelta
from functools import lru_cache
import io
import json
import math
import re
import time

SERIES = {"KRW": "DEXKOUS", "TWD": "DEXTAUS", "JPY": "DEXJPUS", "EUR": "DEXUSEU"}
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
STOCKS = {"Inventory", "Cash", "Noncurrent long-term debt", "Total debt", "Debt",
          "Total assets", "Total liabilities", "Total equity", "Cash and equivalents"}


def parse_rates(currency, text):
    """Normalize each day's quote to USD per one reporting currency unit."""
    code = SERIES[currency]
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames not in (["observation_date", code], ["DATE", code]):
        raise ValueError(f"Unexpected FRED series for {currency}")
    result = {}
    for row in reader:
        day = date.fromisoformat(row[reader.fieldnames[0]]).isoformat()
        if row[code] in ("", "."):
            continue
        quote = float(row[code])
        if not math.isfinite(quote) or quote <= 0 or day in result:
            raise ValueError(f"Invalid {currency} observation")
        result[day] = quote if currency == "EUR" else 1 / quote
    if not result:
        raise ValueError(f"Empty FRED series for {currency}")
    return result


def collect(fetch, unavailable=None):
    rates = {}
    for currency, series in SERIES.items():
        if rates:
            time.sleep(1)
        try:
            rates[currency] = parse_rates(currency, fetch(series))
        except (ValueError, OSError) as exc:
            if unavailable is None:
                raise
            unavailable.append([series, type(exc).__name__])
    return rates


def window(row):
    label = str(row["period"])
    basis = row.get("basis")
    if re.fullmatch(r"[0-9]{4}( Q[1-4])?", label):
        if row.get("unit") != "KRW":
            return None
        year = int(label[:4])
        month = 12 if len(label) == 4 else int(label[-1]) * 3
        end = date(year, month, calendar.monthrange(year, month)[1])
    else:
        end = date.fromisoformat(label)
    if basis == "instant" or row["metric"] in STOCKS:
        return end.replace(day=1), end, "close"
    if basis == "month":
        return end.replace(day=1), end.replace(day=calendar.monthrange(end.year, end.month)[1]), "average"
    if row.get("start"):
        start = date.fromisoformat(row["start"])
    elif basis == "ytd":
        start = date(end.year, 1, 1)
    elif basis in ("annual", "cash_flow_investing", "overview_accrual", "quarter", "quarterly"):
        if end.day != calendar.monthrange(end.year, end.month)[1]:
            return None
        count = 3 if basis in ("quarter", "quarterly") else 12
        year, month = divmod(end.year * 12 + end.month - count, 12)
        start = date(year, month + 1, 1)
    else:
        return None
    return start, end, "average"


def apply_financial_fx(payload, local_file=None):
    rates = payload.pop("financial_fx", {})
    if not rates and local_file and local_file.is_file():
        rates = json.loads(local_file.read_text(encoding="utf8"))

    @lru_cache(maxsize=2048)
    def rate(currency, start, end, method):
        series = rates.get(currency, {})
        if not series or not 0 <= (end - start).days <= 400:
            return None
        points = []
        for offset in range((end - start).days + 1):
            day = start + timedelta(days=offset)
            value = series.get(day.isoformat())
            if value is not None:
                if not math.isfinite(value) or value <= 0:
                    return None
                points.append((day, value))
        if not points or (end - points[-1][0]).days > 4:
            return None
        if method == "close":
            points = points[-1:]
        elif (points[0][0] - start).days > 4 or any(
                (b[0] - a[0]).days > 5 for a, b in zip(points, points[1:])):
            return None
        return dict(series=SERIES[currency], method=method, start=start.isoformat(), end=end.isoformat(),
                    last=points[-1][0].isoformat(), observations=len(points),
                    rate=math.fsum(v for _, v in points) / len(points))

    for row in payload.get("financials", []):
        unit = row.get("unit")
        if unit not in SERIES or row.get("value") is None:
            continue
        try:
            period = window(row)
            fx = rate(unit, *period) if period else None
        except (TypeError, KeyError, ValueError, OverflowError):
            fx = None
        if fx:
            row["fx"] = fx
            row["usd"] = row["value"] * fx["rate"]
        elif row["value"] == 0:
            row["usd"] = 0
    return payload
