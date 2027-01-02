"""Offline checks for Taiwan OGDL reference files, never bilateral trade rows."""

import csv
import hashlib
import io
import re
import unicodedata
from datetime import date
from decimal import Decimal

LABELS = ("貨品號列", "實施日期", "截止日期", "中文貨名", "英文貨名")
AMOUNTS = {
    "exports": "出口總值", "domestic_exports": "出口", "reexports": "復出口",
    "imports": "進口總值", "domestic_imports": "進口", "reimports": "復進口",
    "balance": "出入超",
}
PUBLISHERS = {5971: "經濟部國際貿易署", 6053: "財政部關務署"}

# Taiwan Executive Yuan Gazette, 2023-10-30, entries 387–392. This is an
# independent checkpoint, not an effective date or a cross-year assignment.
GAZETTE = "https://gazette.nat.gov.tw/EG_FileManager/eguploadpub/eg029204/ch04/type3/gov31/num14/images/Eg01.pdf#page=39"
CHECKPOINT = "2023-10-30"
RAM_CODES = {
    "85423200216": ("DRAM", "die"), "85423200225": ("DRAM", "wafer"),
    "85423200234": ("DRAM", "IC"), "85423200314": ("SRAM", "die"),
    "85423200323": ("SRAM", "wafer"), "85423200332": ("SRAM", "IC"),
}


def ram_checkpoint(records):
    """Compare only full CCC codes in force on the independent reference date."""
    current = {r["code"]: r for r in records if r["start"] <= CHECKPOINT
               and (not r["end"] or r["end"] >= CHECKPOINT)}
    return dict(date=CHECKPOINT, source=GAZETTE, codes=[
        dict(code=code, family=family, form=form, present=code in current)
        for code, (family, form) in RAM_CODES.items()
    ])


def _year(text):
    if not re.fullmatch(r"[0-9]{2,4}", text):
        raise ValueError("Expected a Gregorian or ROC year")
    year = int(text) + (1911 if len(text) < 4 else 0)
    if year < 1912:
        raise ValueError("Invalid year")
    return year


def _date(text):
    match = re.fullmatch(r"([0-9]{2,4})[-/.]([0-9]{1,2})[-/.]([0-9]{1,2})", text)
    if not match:
        match = re.fullmatch(r"([0-9]{2,4})([0-9]{2})([0-9]{2})", text)
    if not match:
        raise ValueError("Invalid CCC effective date")
    return date(_year(match[1]), int(match[2]), int(match[3])).isoformat()


def _catalogue(rows):
    result = []
    for row in rows:
        code = re.sub(r"[. -]", "", row["貨品號列"])
        if not re.fullmatch(r"[0-9]{2,11}", code):
            raise ValueError("Invalid CCC code")
        if not code.startswith(("854232", "852351")):
            continue
        start = _date(row["實施日期"])
        # Dataset 5971 uses seven nines when no end date is specified.
        end = None if row["截止日期"] in ("", "9999999") else _date(row["截止日期"])
        if end and end < start:
            raise ValueError(f"Reversed validity dates for {code}")
        if not (row["中文貨名"] or row["英文貨名"]):
            raise ValueError(f"Missing description for {code}")
        result.append(dict(code=code, native=row["貨品號列"], start=start, end=end,
                           zh=row["中文貨名"], en=row["英文貨名"]))
    result.sort(key=lambda item: (item["code"], item["start"]))
    for prev, curr in zip(result, result[1:]):
        if prev["code"] == curr["code"] and (not prev["end"] or prev["end"] >= curr["start"]):
            raise ValueError(f"Overlapping CCC definitions for {curr['code']}")
    return result


def _amount(text, signed):
    if text in {"", "-", "--", "...", "…", "X", "*"}:
        return None
    if not re.fullmatch(r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,3})?", text):
        raise ValueError("Invalid thousand-TWD value")
    number = Decimal(text.replace(",", ""))
    if number.adjusted() > 18:
        raise ValueError("Amount exceeds the supported range")
    amount = int(number * 1000)
    if amount < 0 and not signed:
        raise ValueError("Negative gross trade")
    return amount


def _totals(rows):
    result = {}
    for row in rows:
        if not re.fullmatch(r"[0-9]{1,2}", row["月份"]):
            raise ValueError("Expected a single month")
        period = date(_year(row["年度"]), int(row["月份"]), 1).isoformat()[:7]
        if period in result:
            raise ValueError(f"Duplicate month {period}")
        raw = {key: row[name + "(新臺幣千元)"] for key, name in AMOUNTS.items()}
        values = {key: _amount(value, key == "balance") for key, value in raw.items()}
        checks = {}
        for total, a, b in (("exports", "domestic_exports", "reexports"),
                            ("imports", "domestic_imports", "reimports"),
                            ("balance", "exports", "imports")):
            x, y, z = values[total], values[a], values[b]
            checks[total] = None if None in (x, y, z) else x - y + (z if total == "balance" else -z)
        result[period] = dict(period=period, twd=values, residual_twd=checks,
                              missing={k: raw[k] for k, v in values.items() if v is None})
    return [result[key] for key in sorted(result)]


def audit_reference(raw: bytes, dataset: int, encoding: str = "utf-8-sig") -> dict:
    if dataset not in PUBLISHERS or encoding not in {"utf-8-sig", "cp950"}:
        raise ValueError("Unsupported Taiwan reference format")
    reader = csv.reader(io.StringIO(raw.decode(encoding), newline=""), strict=True)
    headers = [unicodedata.normalize("NFKC", h).strip() for h in next(reader, [])]
    required = LABELS if dataset == 5971 else ("年度", "月份", *(n + "(新臺幣千元)" for n in AMOUNTS.values()))
    if len(headers) != len(set(headers)) or not set(required).issubset(headers):
        raise ValueError(f"Unexpected or duplicate headers for dataset {dataset}")
    rows = (dict(zip(headers, (v.strip() for v in row), strict=True)) for row in reader
            if row and not (dataset == 5971 and len(row) == 1 and not row[0].strip()))
    records = _catalogue(rows) if dataset == 5971 else _totals(rows)
    if not records:
        raise ValueError("No relevant reference records")
    missing_months = []
    if dataset == 6053:
        months = {r["period"] for r in records}
        first, last = min(months), max(months)
        missing_months = [
            key for year in range(int(first[:4]), int(last[:4]) + 1)
            for month in range(1, 13)
            if first < (key := f"{year:04d}-{month:02d}") < last and key not in months
        ]
    return dict(dataset=dataset, publisher=PUBLISHERS[dataset], url=f"https://data.gov.tw/dataset/{dataset}",
                license="OGDL Taiwan 1.0", sha256=hashlib.sha256(raw).hexdigest(),
                scope="classification_only" if dataset == 5971 else "all_goods_world_only",
                missing_months=missing_months, records=records)
