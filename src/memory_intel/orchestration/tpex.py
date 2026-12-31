"""TPEx monthly sales, Taiwan open data catalogue dataset 56510."""
import csv
from datetime import date
import io
import math
import re
import unicodedata

import httpx

JSON_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O"
CSV_URL = "https://mopsfin.twse.com.tw/opendata/t187ap05_O.csv"
REQUIRED = {"公司代號", "資料年月", "營業收入-當月營收"}


def clean(value):
    text = unicodedata.normalize("NFKC", str(value if value is not None else "")).strip("\ufeff \t\r\n")
    return re.sub(r'^="([0-9]+)"$', r"\1", text)


def period(value):
    text = clean(value)
    match = re.fullmatch(r"(\d{3,4})[年/.-](\d{1,2})月?", text)
    if match:
        year, month = match.groups()
    elif re.fullmatch(r"\d{5,6}", text):
        year, month = text[:-2], text[-2:]
    else:
        raise ValueError("invalid_period")
    year = int(year) + (1911 if len(year) == 3 else 0)
    if year < 1912 or not 1 <= int(month) <= 12:
        raise ValueError("invalid_period")
    return date(year, int(month), 1).isoformat()


def parse_issuer(payload):
    if not isinstance(payload, list) or not payload:
        raise ValueError("empty_response")
    matches = []
    for row in payload:
        if not isinstance(row, dict):
            raise ValueError("invalid_schema")
        item = {clean(k): v for k, v in row.items()}
        if not REQUIRED.issubset(item):
            raise ValueError("invalid_schema")
        if clean(item["公司代號"]) == "8299":
            matches.append(item)
    if not matches:
        raise ValueError("issuer_absent")
    if len(matches) != 1:
        raise ValueError("duplicate_issuer")
    item = matches[0]
    month = period(item["資料年月"])
    text = clean(item["營業收入-當月營收"])
    if not re.fullmatch(r"-?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", text):
        raise ValueError("invalid_amount")
    amount = float(text.replace(",", "")) * 1000
    if not math.isfinite(amount):
        raise ValueError("invalid_amount")
    return month, amount, clean(item.get("出表日期"))


def fetch_phison(client, raw_dir, retrieved):
    checks = []
    for kind, url in (("json", JSON_URL), ("csv", CSV_URL)):
        try:
            response = client.get(url)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            status = f"http_{exc.response.status_code}" if isinstance(exc, httpx.HTTPStatusError) else "network_error"
            checks.append((kind, status))
            continue
        try:
            if kind == "json":
                payload = response.json()
            else:
                text = response.content.decode("utf-8-sig")
                payload = list(csv.DictReader(io.StringIO(text, newline=""), strict=True))
        except (ValueError, csv.Error):
            checks.append((kind, "invalid_format"))
            continue
        try:
            month, amount, issued = parse_issuer(payload)
        except ValueError as exc:
            checks.append((kind, str(exc)))
            if str(exc) == "duplicate_issuer":
                break
            continue
        (raw_dir / f"twse_tpex_monthly.{kind}").write_bytes(response.content)
        source_date = None
        digits = re.sub(r"\D", "", issued)
        if len(digits) in (7, 8):
            year = int(digits[:-4]) + (1911 if len(digits) == 7 else 0)
            try:
                source_date = date(year, int(digits[-4:-2]), int(digits[-2:])).isoformat()
            except ValueError:
                pass
        checks.append((kind, "reported"))
        return dict(company="Phison", company_id="TW:8299", period=month, basis="month",
                    metric="Revenue", unit="TWD", value=amount, currency="TWD", source="TPEx MOPS",
                    url=url, retrieved=retrieved, vintage=source_date or retrieved[:10],
                    source_date=source_date, filing=None, scope="monthly reported revenue"), checks
    return None, checks
