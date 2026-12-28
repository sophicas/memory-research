"""Opt-in official data pulls, kept separate from bilateral trade totals."""
import csv
import io
import json
import math
import os
from datetime import date, datetime, timezone
from pathlib import Path

import httpx

from memory_intel.ingestion.raw_writer import RawArtifactWriter

SERIES = {
    "PCU334413334413": ("Semiconductor PPI", "Index"),
    "IPG3344S": ("Semiconductor and component production", "Index"),
    "A34SNO": ("Computer and electronics orders", "USD millions"),
    "CAPUTLG3344S": ("Semiconductor and component capacity utilization", "%"),
}


def parse_fred(payload, series):
    rows = csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
    if rows.fieldnames != ["observation_date", series]:
        raise ValueError("Unexpected FRED columns")
    points = []
    for row in rows:
        period = date.fromisoformat(row["observation_date"])
        if period.year < 2017:
            continue
        value = None if row[series] in ("", ".") else float(row[series])
        if value is not None and not math.isfinite(value):
            raise ValueError("Invalid FRED value")
        points.append([period.isoformat(), value])
    if not points:
        raise ValueError("No FRED data")
    return points


def refresh_context(data_dir: Path, *, allow_live=False):
    if not allow_live:
        raise ValueError("Pass --allow-live explicitly for official context sources")
    vintage = datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S")
    writer = RawArtifactWriter(data_dir / "raw")
    output = dict(vintage=vintage, data_label="REAL_PARTIAL", series=[], financials=[], policy=[], unavailable=[])
    with httpx.Client(timeout=25) as client:
        def get(source, key, url, params, ext="json", headers=None):
            r = client.get(url, params=params, headers=headers)
            if r.status_code != 200:
                raise ValueError(f"HTTP {r.status_code}")
            stamp = datetime.now(timezone.utc).isoformat()
            writer.write(source_id=source, vintage=vintage, artifact_id=key, ext=ext, payload=r.content,
                         url=url, params=params, http_status=200, content_type=r.headers.get("content-type"),
                         retrieved_at=stamp)
            return r, dict(source=source, retrieved=stamp, url=str(r.url), vintage=vintage)

        for code, (title, unit) in SERIES.items():
            try:
                r, meta = get("macro_fred", code, "https://fred.stlouisfed.org/graph/fredgraph.csv",
                              {"id":code}, "csv")
                output["series"].append(dict(**meta, code=code, title=title, unit=unit,
                                             points=parse_fred(r.content, code)))
            except (ValueError, httpx.HTTPError) as exc:
                output["unavailable"].append([code, str(exc)[:80]])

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

        for cik, name in [("0000723125", "Micron"), ("0000106040", "Western Digital")]:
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


def parse_twse(rows, meta):
    result = []
    for row in rows:
        if row["公司代號"] not in {"2408", "2344"}:
            continue
        result.append(dict(**meta, company=row["公司名稱"], period=f"{int(row['年度'])+1911} Q{int(row['季別'])}",
                           metric="Revenue (YTD)", value=float(row["營業收入"].replace(",", "")), unit="TWD thousands"))
    return result


def parse_sec(company, payload, meta):
    result = []
    facts = payload["facts"]["us-gaap"]
    for field, label in [("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenue"),
                         ("PaymentsToAcquirePropertyPlantAndEquipment", "Capex")]:
        annual = [r for r in facts.get(field, {}).get("units", {}).get("USD", [])
                  if r["form"] == "10-K" and "start" in r and
                  350 <= (date.fromisoformat(r["end"])-date.fromisoformat(r["start"])).days <= 380]
        if annual:
            r = max(annual, key=lambda x: (x["end"], x["filed"]))
            result.append(dict(**meta, company=company, period=r["end"], metric=label,
                               value=r["val"], unit="USD", filing=r["accn"]))
    return result
