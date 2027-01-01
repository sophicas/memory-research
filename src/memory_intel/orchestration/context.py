"""Opt-in official data pulls, kept separate from bilateral trade totals."""
import csv
import io
import json
import math
import os
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from memory_intel.ingestion.raw_writer import RawArtifactWriter

SEC_ISSUERS = (
    ("0000723125", "Micron"), ("0002023554", "Sandisk"), ("0000106040", "Western Digital"),
    ("0000789019", "Microsoft"), ("0001326801", "Meta"),
    ("0001652044", "Alphabet"), ("0001018724", "Amazon"),
    ("0000937966", "ASML"), ("0000707549", "Lam Research"),
    ("0000006951", "Applied Materials"), ("0000319201", "KLA"),
)

WORLD_BANK_COUNTRIES = ("CHN", "JPN", "KOR", "SGP", "TWN", "USA")
WORLD_BANK_INDICATORS = {
    "NV.IND.MANF.KD.ZG": ("Manufacturing value-added growth", "%"),
    "NY.GDP.MKTP.KD.ZG": ("GDP growth", "%"),
}

SERIES = {
    "PCU334413334413": ("Semiconductor PPI", "Index"),
    "IPG3344S": ("Semiconductor and component production", "Index"),
    "A34SNO": ("Computer and electronics orders", "USD millions"),
    "CAPUTLG3344S": ("Semiconductor and component capacity utilization", "%"),
}


def parse_fred(payload, series, start_year=2017):
    rows = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
    if rows.fieldnames != ["observation_date", series]:
        raise ValueError("Unexpected FRED columns")
    points = []
    for row in rows:
        period = date.fromisoformat(row["observation_date"])
        if period.year < start_year:
            continue
        value = None if row[series] in ("", ".") else float(row[series])
        if value is not None and not math.isfinite(value):
            raise ValueError("Invalid FRED value")
        points.append([period.isoformat(), value])
    if not points:
        raise ValueError("No FRED data")
    return points


def refresh_context(data_dir: Path, *, allow_live=False, start_year=None):
    if start_year is None:
        from memory_intel.ingestion.registry import load_app_config
        start_year = load_app_config()["history"]["target_start_year"]
    if not 2010 <= start_year <= datetime.now(UTC).year:
        raise ValueError("Invalid context start year")
    if not allow_live:
        raise ValueError("Pass --allow-live explicitly for official context sources")
    vintage = datetime.now(UTC).strftime("v%Y%m%d_%H%M%S")
    writer = RawArtifactWriter(data_dir / "raw")
    output = dict(vintage=vintage, data_label="REAL_PARTIAL", series=[], financials=[], policy=[], unavailable=[])
    with httpx.Client(timeout=25) as client:
        def get(source, key, url, params, ext="json", headers=None):
            r = client.get(url, params=params, headers=headers)
            if r.status_code != 200:
                raise ValueError(f"HTTP {r.status_code}")
            stamp = datetime.now(UTC).isoformat()
            writer.write(source_id=source, vintage=vintage, artifact_id=key, ext=ext, payload=r.content,
                         url=url, params=params, http_status=200, content_type=r.headers.get("content-type"),
                         retrieved_at=stamp)
            return r, dict(source=source, retrieved=stamp, url=str(r.url), vintage=vintage)

        for code, (title, unit) in SERIES.items():
            try:
                r, meta = get("macro_fred", code, "https://fred.stlouisfed.org/graph/fredgraph.csv",
                              {"id":code}, "csv")
                output["series"].append(dict(**meta, code=code, title=title, unit=unit,
                                             frequency="monthly", points=parse_fred(r.content, code, start_year)))
            except (ValueError, httpx.HTTPError) as exc:
                output["unavailable"].append([code, str(exc)[:80]])

        # Keyless World Bank proxies provide regional demand context. They remain
        # separate from customs totals and are annual, so the UI must not imply
        # monthly trade precision.
        countries = ";".join(WORLD_BANK_COUNTRIES)
        for indicator, (title, unit) in WORLD_BANK_INDICATORS.items():
            try:
                r, meta = get("macro_world_bank", indicator.replace(".", "_"),
                    f"https://api.worldbank.org/v2/country/{countries}/indicator/{indicator}",
                    {"format": "json", "date": f"{start_year}:2026", "per_page": "500"})
                for country, points in parse_world_bank(r.content, start_year).items():
                    output["series"].append(dict(**meta, code=f"WB_{country}_{indicator}",
                        title=f"{title} · {country}", unit=unit, frequency="annual", points=points))
            except (ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
                output["unavailable"].append([f"World Bank {indicator}", str(exc)[:80]])

        try:
            r, meta = get("policy_us_bis_export_controls", "bis",
                "https://www.federalregister.gov/api/v1/documents.json",
                {"conditions[agencies][]":"industry-and-security-bureau", "conditions[term]":"semiconductor",
                 "conditions[type][]":"RULE", "order":"newest", "per_page":20})
            output["policy"] = [dict(**meta, title=row["title"], date=row["publication_date"],
                                      link=row["html_url"]) for row in r.json()["results"]
                                if row["html_url"].startswith("https://www.federalregister.gov/")]
        except (ValueError, KeyError, httpx.HTTPError) as exc:
            output["unavailable"].append(["BIS", str(exc)[:80]])

        try:
            r, meta = get("filings_tw_mops", "income", "https://openapi.twse.com.tw/v1/opendata/t187ap06_L_ci", {})
            output["financials"].extend(parse_twse(r.json(), meta))
        except (ValueError, KeyError, httpx.HTTPError) as exc:
            output["unavailable"].append(["TWSE", str(exc)[:80]])

        for cik, name in SEC_ISSUERS:
            if not os.getenv("SEC_USER_AGENT"):
                output["unavailable"].append([name, "SEC_USER_AGENT required"])
                continue
            try:
                r, meta = get("filings_sec_edgar", cik,
                    f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", {},
                    headers={"User-Agent":os.environ["SEC_USER_AGENT"]})
                output["financials"].extend(parse_sec(name, r.json(), meta))
            except (ValueError, KeyError, httpx.HTTPError) as exc:
                output["unavailable"].append([name, type(exc).__name__])
        from .filings import keyed_filings
        keyed_filings(client, writer, output)
        from .news import refresh_signals
        refresh_signals(client, output)
    if not set(SERIES.keys()).difference({"CAPUTLG3344S"}) <= {s["code"] for s in output["series"]}:
        print(output["unavailable"])
        raise ValueError("Missing cycle coverage")
    dest = data_dir / "context"
    dest.mkdir(parents=True, exist_ok=True)
    version = dest / (vintage + ".json")
    version.write_text(json.dumps(output, ensure_ascii=False, allow_nan=False), encoding="utf8")
    (dest / "active.txt").write_text(vintage, encoding="ascii")
    print(vintage, [s["code"] for s in output["series"]], len(output["policy"]), len(output["financials"]),
          output["unavailable"])



def parse_world_bank(payload: bytes, start_year=2017) -> dict[str, list[list[str | float | None]]]:
    """Parse annual World Bank indicator JSON into country-keyed points."""
    data = json.loads(payload.decode("utf-8"))
    if not isinstance(data, list) or len(data) < 2 or not isinstance(data[1], list):
        raise ValueError("Unexpected World Bank response")
    result: dict[str, list[list[str | float | None]]] = {}
    for row in data[1]:
        if not isinstance(row, dict):
            continue
        country = str(row.get("countryiso3code") or "").upper()
        year = str(row.get("date") or "")
        if country not in WORLD_BANK_COUNTRIES or not year.isdigit() or int(year) < start_year:
            continue
        raw = row.get("value")
        value = None if raw is None else float(raw)
        if value is not None and not math.isfinite(value):
            value = None
        result.setdefault(country, []).append([f"{year}-01-01", value])
    if not result:
        raise ValueError("No World Bank observations")
    for points in result.values():
        points.sort(key=lambda point: point[0])
    return result

def parse_twse(rows, meta):
    result = []
    for row in rows:
        if row["公司代號"] not in {"2408", "2344", "2337"}:
            continue
        result.append(dict(**meta, company=row["公司名稱"], period=f"{int(row['年度'])+1911} Q{int(row['季別'])}",
                           metric="Revenue (YTD)", value=float(row["營業收入"].replace(",", "")), unit="TWD thousands"))
    return result


def parse_sec(company, payload, meta):
    result = []
    facts = payload["facts"].get("us-gaap", {})
    currency = "EUR" if company == "ASML" else "USD"
    annual_form = "20-F" if company == "ASML" else "10-K"
    flows = {
        "RevenueFromContractWithCustomerExcludingAssessedTax": "Revenue",
        "OperatingIncomeLoss": "Operating income", "NetIncomeLoss": "Net income",
        "ResearchAndDevelopmentExpense": "R&D", "GrossProfit": "Gross profit",
        "NetCashProvidedByUsedInOperatingActivities": "Operating cash flow",
        "PaymentsToAcquirePropertyPlantAndEquipment": "Capex",
    }
    balances = {
        "InventoryNet": "Inventory", "CashAndCashEquivalentsAtCarryingValue": "Cash",
        "LongTermDebtNoncurrent": "Noncurrent long-term debt",
    }
    for field, label in (flows | balances).items():
        tags = [field]
        if company == "Alphabet" and label == "Revenue":
            # Prefer total revenue on same-accession ties. Keep the selected concept for audits.
            tags.append("Revenues")
        entries = [dict(row, concept=tag) for tag in tags
                   for row in facts.get(tag, {}).get("units", {}).get(currency, [])]
        entries.sort(key=lambda r: (r.get("filed") or "", r.get("accn") or ""))
        for form, basis, low, high in [(annual_form, "annual", 350, 380),
                                       ("10-Q", "quarterly", 80, 100)]:
            intervals = {}
            for row in entries:
                if row.get("form") not in (form, form + "/A"):
                    continue
                end = row["end"]
                start = row.get("start")
                if field in flows:
                    if not start or not low <= (date.fromisoformat(end)-date.fromisoformat(start)).days <= high:
                        continue
                elif start or (basis == "quarterly" and row.get("fp") not in {"Q1","Q2","Q3"}):
                    continue
                filings = intervals.setdefault((start, end), {})
                prior = filings.get(row["accn"])
                if prior and prior["concept"] == row["concept"] and prior["val"] != row["val"]:
                    raise ValueError("Conflicting values for one SEC filing and fiscal interval")
                filings[row["accn"]] = row
            for start, end in sorted(intervals, key=lambda k: k[1], reverse=True):
                versions = [dict(filing=r["accn"], source_date=r.get("filed"), form=r["form"],
                                 concept=r["concept"], value=r["val"])
                            for r in intervals[start, end].values()]
                # Comparative disclosures are evidence, never extra analytical observations.
                result.append({**meta, **versions[-1], "company": company, "period": end,
                               "start": start, "metric": label, "unit": currency, "basis": basis,
                               "scope": "consolidated issuer results", "prior_filings": versions[:-1]})
    # Derive ratios only from the same filing and fiscal interval, never from YTD cash flows.
    periods = {}
    for row in result:
        periods.setdefault((row["basis"], row["start"], row["period"], row["filing"]), {})[row["metric"]] = row
    for metrics in periods.values():
        for left, right, label in [("Gross profit", "Revenue", "Gross margin"),
                                   ("Operating cash flow", "Capex", "FCF")]:
            if left not in metrics or right not in metrics:
                continue
            a, b = metrics[left]["value"], metrics[right]["value"]
            if label == "Gross margin" and b <= 0:
                continue
            evidence = {k: v for k, v in metrics[left].items() if k not in {"prior_filings", "concept"}}
            result.append(dict(evidence, metric=label, calculated=True,
                               value=100*a/b if label == "Gross margin" else a-b,
                               unit="%" if label == "Gross margin" else currency))
    return result
