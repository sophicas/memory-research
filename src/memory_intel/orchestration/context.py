"""Opt-in official data pulls, kept separate from bilateral trade totals."""
import csv
import io
import json
import math
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from memory_intel.ingestion.raw_writer import RawArtifactWriter
from .sec_candidates import CANDIDATES, annual_form as issuer_annual_form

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
            from .twse import INCOME_URL
            r, meta = get("filings_tw_mops", "income", INCOME_URL, {})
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
        keyed_filings(client, writer, output, start_year=start_year)
        from memory_intel.financial_fx import collect, URL
        def fx_csv(code):
            try:
                return get("macro_fred", code, URL, {"id": code}, ext="csv")[0].text
            except httpx.HTTPError as exc:
                raise OSError("FX unavailable") from exc
        output["financial_fx"] = collect(fx_csv, output["unavailable"])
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
    from .twse import income_records
    return [dict(row, vintage=meta["vintage"]) for row in income_records(rows, meta["retrieved"])]


LAM_PURCHASES = "Capex including intangibles"
LAM_RESIDUAL = "Cash flow after Capex including intangibles"


def _flow_quarters(entries, reported, label, *, cash, company):
    """Use consecutive YTD cash flows or annual less nine months for income statements."""
    spans = {"Q1": (84, 98), "Q2": (175, 189), "Q3": (266, 280), "FY": (364, 371)}
    previous = {"Q2": "Q1", "Q3": "Q2", "FY": "Q3"} if cash else {"FY": "Q3"}
    buckets = {}
    for row in entries:
        fp = row.get("fp")
        form = "10-K" if fp == "FY" else "10-Q"
        if fp not in spans or row.get("form") not in {form, form + "/A"}:
            continue
        if not row.get("start") or not row.get("end"):
            continue
        end = date.fromisoformat(row["end"])
        days = (end - date.fromisoformat(row["start"])).days + 1
        low, high = spans[fp]
        if low <= days <= high:
            buckets.setdefault((row["start"], fp), []).append(row)

    def stable(rows):
        # Comparative figures can appear in later filings. A changed cumulative
        # amount makes cross-filing subtraction unsafe without a bridge.
        if not rows or len({(r["end"], r["val"], r["concept"]) for r in rows}) != 1:
            return None
        if any(not r.get("accn") or not r.get("filed") or not r.get("fy") or
               r["filed"] < r["end"] or not math.isfinite(r["val"]) for r in rows):
            return None
        return rows[0]  # entries are sorted by filing date and accession

    candidates = {}
    for (start, fp), rows in buckets.items():
        if fp not in previous:
            continue
        current = stable(rows)
        prior = stable(buckets.get((start, previous[fp])))
        if not current or not prior or current["end"] in reported:
            continue
        if current["concept"] != prior["concept"]:
            continue
        if current["fy"] != prior["fy"] or current["filed"] <= prior["filed"]:
            continue
        if current["accn"] == prior["accn"]:
            continue
        # WDC began presenting flash as discontinued operations after the spin-off.
        # Filing dates bracket a possible change in scope even with the same XBRL tag.
        if company == "Western Digital" and prior["filed"] < "2025-02-21" <= current["filed"]:
            continue
        first = date.fromisoformat(prior["end"]) + timedelta(days=1)
        if not 84 <= (date.fromisoformat(current["end"]) - first).days + 1 <= 98:
            continue
        value = current["val"] - prior["val"]
        if label in {"Capex", LAM_PURCHASES} and min(value, prior["val"]) < 0:
            continue
        inputs = [dict(start=start, period=r["end"], filing=r["accn"], form=r["form"],
                       source_date=r["filed"], value=r["val"]) for r in (current, prior)]
        candidates.setdefault(current["end"], []).append(dict(
            start=first.isoformat(), period=current["end"], filing=current["accn"],
            form=current["form"], source_date=current["filed"], concept=current["concept"],
            value=value, calculated=True, cumulative_inputs=inputs))
    for options in candidates.values():
        if len(options) == 1:
            yield options[0]


def parse_sec(company, payload, meta):
    result = []
    facts = payload["facts"].get("us-gaap", {})
    currency = "EUR" if company == "ASML" else "USD"
    annual_form = issuer_annual_form(company)
    flows = {
        "RevenueFromContractWithCustomerExcludingAssessedTax": "Revenue",
        "OperatingIncomeLoss": "Operating income", "NetIncomeLoss": "Net income",
        "ResearchAndDevelopmentExpense": "R&D", "GrossProfit": "Gross profit",
        "NetCashProvidedByUsedInOperatingActivities": "Operating cash flow",
        "PaymentsToAcquirePropertyPlantAndEquipment": "Capex",
    }
    if company == "Lam Research":
        # Combined line in Lam's consolidated cash flow statement. Never add to PP&E.
        flows["PaymentsToAcquireProductiveAssets"] = LAM_PURCHASES
    balances = {
        "InventoryNet": "Inventory", "CashAndCashEquivalentsAtCarryingValue": "Cash",
        "LongTermDebtNoncurrent": "Noncurrent long-term debt",
    }
    for field, label in (flows | balances).items():
        tags = [field]
        if company in CANDIDATES and label == "Revenue":
            # Conflicting values for one accession still fail closed below.
            tags = ["SalesRevenueNet", "Revenues", field]
        elif company == "Alphabet" and label == "Revenue":
            # Prefer total revenue on same-accession ties. Keep the selected concept for audits.
            tags.append("Revenues")
        elif company == "Amazon" and label == "Capex":
            # Amazon tags gross cash purchases of property and equipment with the
            # broader productive-assets concept. Exclude net purchases and leases.
            tags.insert(0, "PaymentsToAcquireProductiveAssets")
        elif company == "ASML" and label == "Revenue":
            # Legacy consolidated US GAAP net sales. Never sum product and service tags.
            tags = ["SalesRevenueNet", "Revenues", field]
        entries = [dict(row, concept=tag) for tag in tags
                   for row in facts.get(tag, {}).get("units", {}).get(currency, [])]
        entries.sort(key=lambda r: (r.get("filed") or "", r.get("accn") or ""))
        domestic_flow = field in flows and annual_form == "10-K"
        cash = label in {"Operating cash flow", "Capex", LAM_PURCHASES}
        annual_filings = set()
        for form, basis, low, high in [(annual_form, "annual", 350, 380),
                                       ("10-Q", "quarterly", 80, 100)]:
            intervals = {}
            for row in entries:
                # Accept an explicit fourth-quarter flow in an annual filing.
                q4 = (domestic_flow and basis == "quarterly" and row.get("form") in {"10-K", "10-K/A"}
                      and row.get("fp") == "FY" and row.get("fy") and row.get("accn")
                      and (row["end"], row["fy"], row["accn"], row["concept"]) in annual_filings)
                if not q4 and row.get("form") not in (form, form + "/A"):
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
                if prior and prior["val"] != row["val"] and (
                        prior["concept"] == row["concept"] or company != "Alphabet" or label != "Revenue"):
                    raise ValueError("Conflicting values for one SEC filing and fiscal interval")
                filings[row["accn"]] = row
            for start, end in sorted(intervals, key=lambda k: k[1], reverse=True):
                filings = intervals[start, end]
                if basis == "annual":
                    annual_filings.update((end, f.get("fy"), f.get("accn"), f["concept"])
                                          for f in filings.values() if f.get("fp") == "FY")
                versions = [dict(filing=r["accn"], source_date=r.get("filed"), form=r["form"],
                                 concept=r["concept"], value=r["val"])
                            for r in filings.values()]
                # Comparative disclosures are evidence, never extra analytical observations.
                result.append({**meta, **versions[-1], "company": company, "period": end,
                               "start": start, "metric": label, "unit": currency, "basis": basis,
                               "scope": "consolidated issuer results", "prior_filings": versions[:-1]})
        if domestic_flow:
            reported = {r["period"] for r in result if r["metric"] == label and r["basis"] == "quarterly"}
            for quarter in _flow_quarters(entries, reported, label, cash=cash, company=company):
                result.append(dict(meta, **quarter, company=company, metric=label, unit=currency,
                                   basis="quarterly", scope="consolidated issuer results"))
    from .sec_debt import debt_facts
    result.extend(debt_facts(company, facts, meta))
    # Both legs must have the same interval and filing chain.
    periods = {}
    for row in result:
        periods.setdefault((row["basis"], row["start"], row["period"], row["filing"]), {})[row["metric"]] = row
    for _, metrics in sorted(periods.items(), key=lambda item: item[0][2]):
        for left, right, label in [("Gross profit", "Revenue", "Gross margin"),
                                   ("Operating cash flow", "Capex", "FCF"),
                                   ("Operating cash flow", LAM_PURCHASES, LAM_RESIDUAL)]:
            if left not in metrics or right not in metrics:
                continue
            def chain(metric):
                return [(r["filing"], r["start"], r["period"]) for r in metrics[metric].get("cumulative_inputs", [])]
            if chain(left) != chain(right):
                continue
            a, b = metrics[left]["value"], metrics[right]["value"]
            if (label == "Gross margin" and b <= 0) or (label != "Gross margin" and b < 0):
                continue
            evidence = {k: v for k, v in metrics[left].items() if k not in {"prior_filings", "concept", "cumulative_inputs"}}
            if chain(left):
                evidence["input_filings"] = [item[0] for item in chain(left)]
            result.append(dict(evidence, metric=label, calculated=True,
                               value=100*a/b if label == "Gross margin" else a-b,
                               unit="%" if label == "Gross margin" else currency))
    return result
