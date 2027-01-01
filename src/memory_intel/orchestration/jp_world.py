"""Independent Japan Customs Values by Commodity comparison in native yen."""
import csv
from collections import defaultdict
import io
import re

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

# Source index https://www.customs.go.jp/toukei/info/tsdl_e.htm
# Year: (e-Stat export file, import file, last month included).
FILES = {
    2017: ("000031670698", "000031670699", 12),
    2018: ("000031792534", "000031792535", 12),
    2019: ("000031907312", "000031907313", 12),
    2020: ("000032046080", "000032046081", 12),
    2021: ("000032254758", "000032254759", 12),
    2022: ("000040117465", "000040117466", 12),
    2023: ("000040223253", "000040223254", 12),
    2024: ("000040368877", "000040368878", 12),
    2025: ("000040524662", "000040524663", 12),
    2026: ("000040552095", "000040552096", 11),
}


def parse_values(raw, year, flow, products, last, *, by_code=False):
    """Use the nine-digit lines alone. Never fill future or blank months with zero."""
    if flow not in ("import", "export") or not 1 <= last <= 12:
        raise ValueError("Invalid publication scope")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp932")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    fields = [name.strip() for name in next(reader)]
    # Archived 2009–2016 files spell April "Apl". Reject ambiguous dual headers below.
    if 2009 <= year <= 2016:
        fields = ["Value-Apr" if f == "Value-Apl" else f for f in fields]
    months = ["Value-" + m for m in MONTHS[:last]]
    required = {"Exp or Imp", "Year", "HS", "Value-Year", *months}
    if not required.issubset(fields) or len(fields) != len(set(fields)) or "Country" in fields:
        raise ValueError("Unexpected commodity file schema")
    seen = set()
    totals = defaultdict(int)
    missing = set()
    for cells in reader:
        if not cells:
            continue
        if len(cells) != len(fields):
            raise ValueError("Malformed commodity row")
        row = dict(zip(fields, (c.strip() for c in cells)))
        code = row["HS"].strip("'")
        if code[:6] not in products or not re.fullmatch(r"[0-9]{9}", code):
            continue
        if row["Year"] != str(year) or row["Exp or Imp"] != ("1" if flow == "export" else "2"):
            raise ValueError("Unexpected period or direction")
        if code in seen:
            raise ValueError("Duplicate commodity")
        seen.add(code)
        amounts = []
        for i, field in enumerate(months, 1):
            key = (f"{year}-{i:02}", flow, code if by_code else code[:6])
            value = row[field]
            if not value:
                missing.add(key)
                continue
            if not re.fullmatch("[0-9]+", value):
                raise ValueError("Invalid monthly amount")
            amounts.append(int(value))
            totals[key] += int(value) * 1000
        if len(amounts) == last and sum(amounts) != int(row["Value-Year"]):
            raise ValueError("Cumulative value differs from published months")
    if {code[:6] for code in seen} != set(products):
        raise ValueError("Missing national products")
    return {k: v for k, v in totals.items() if k not in missing}
