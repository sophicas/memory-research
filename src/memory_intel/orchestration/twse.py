"""TWSE income statements shared by the context and disclosure feeds."""
import calendar
from datetime import date
import math
import re


INCOME_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap06_L_ci"
TWSE_COMPANIES = {"2408": ("Nanya Technology", "TW:2408"), "2344": ("Winbond Electronics", "TW:2344"),
                  "2337": ("Macronix", "TW:2337"), "8299": ("Phison", "TW:8299")}

INCOME = {"營業收入": "Revenue", "營業毛利（毛損）": "Gross profit",
          "營業利益（損失）": "Operating income", "本期淨利（淨損）": "Net income"}


def amount(value: object) -> float | None:
    if value is None:
        return None
    s = str(value).strip().replace(",", "")
    if not s or s in {"-", "--", "N/A", "不適用"}:
        return None
    try:
        amount = float(s)
        return amount if math.isfinite(amount) else None
    except ValueError:
        return None


def exchange_date(value: object) -> str | None:
    s = re.sub(r"[^0-9]", "", str(value or ""))
    if len(s) not in (7, 8):
        return None
    try:
        year = int(s[:-4]) + (1911 if len(s) == 7 else 0)
        return date(year, int(s[-4:-2]), int(s[-2:])).isoformat()
    except ValueError:
        return None


def statement_period(row: dict) -> tuple[str | None, str | None]:
    year, quarter = str(row.get("年度", "")).strip(), str(row.get("季別", "")).strip()
    if not re.fullmatch(r"[0-9]{3,4}", year) or not re.fullmatch(r"0?[1-4]", quarter):
        return None, None
    y = int(year) + (1911 if len(year) == 3 else 0)
    if y < 1912:
        return None, None
    month = int(quarter) * 3
    return date(y, month, calendar.monthrange(y, month)[1]).isoformat(), "annual" if month == 12 else "ytd"


def income_records(rows, retrieved):
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("Expected TWSE statement rows")
    for row in rows:
        code = str(row.get("公司代號", "")).strip()
        if code not in TWSE_COMPANIES or code == "8299":
            continue
        company, issuer = TWSE_COMPANIES[code]
        period, basis = statement_period(row)
        if not period:
            raise ValueError(f"Invalid TWSE reporting period for {code}")
        source_date = exchange_date(row.get("出表日期"))
        for key, metric in INCOME.items():
            value = amount(row.get(key))
            if value is not None and math.isfinite(value * 1000):
                yield dict(company=company, company_id=issuer, period=period, basis=basis,
                           metric=metric, unit="TWD", currency="TWD", value=value * 1000,
                           source="TWSE MOPS", url=INCOME_URL, retrieved=retrieved,
                           vintage=source_date or retrieved[:10], source_date=source_date,
                           filing=None, scope="consolidated reported accounts")


def canonical_income(row):
    """Adapt the three pre-migration context rows without rewriting stored vintages."""
    code = {"旺宏": "2337", "華邦電": "2344", "南亞科": "2408"}.get(row.get("company"))
    if not (code and row.get("source") == "filings_tw_mops" and row.get("metric") == "Revenue (YTD)"
            and row.get("unit") == "TWD thousands"):
        return row
    match = re.fullmatch(r"(20[0-9]{2}) Q([1-4])", str(row.get("period")))
    if not match:
        return row
    item = {"公司代號": code, "年度": match[1], "季別": match[2], "營業收入": row.get("value")}
    fact = next(income_records([item], row.get("retrieved") or ""), None)
    return {**row, **fact, "vintage": row.get("vintage")} if fact else row
