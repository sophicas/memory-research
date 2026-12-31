"""Optional annual consolidated accounts. Never persist credential-bearing URLs."""
import csv
import io
import os
import re
from datetime import UTC, datetime, timedelta
from zipfile import BadZipFile, ZipFile

import httpx


DART_STATEMENT_LABELS = {
    ("BS", "ifrs-full_Inventories"): "Inventory",
    ("BS", "ifrs-full_CashAndCashEquivalents"): "Cash",
    ("BS", "ifrs-full_LongtermBorrowings"): "Noncurrent long-term debt",
    ("IS", "ifrs-full_GrossProfit"): "Gross profit",
    ("CIS", "ifrs-full_GrossProfit"): "Gross profit",
    ("IS", "ifrs-full_Revenue"): "Revenue",
    ("CIS", "ifrs-full_Revenue"): "Revenue",
    ("IS", "dart_OperatingIncomeLoss"): "Operating income",
    ("CIS", "dart_OperatingIncomeLoss"): "Operating income",
    ("CF", "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"): "Capex",
    ("CF", "ifrs-full_CashFlowsFromUsedInOperatingActivities"): "Operating cash flow",
}

EDINET_REVENUE_TAGS = {
    "RevenueIFRS",
    "Revenue",
    "NetSales",
    "RevenueIFRSSummaryOfBusinessResults",
}

EDINET_DOC_ID_RE = re.compile(r"S[A-Z0-9]{7}")

EDINET_CASHFLOW_CAPEX_TAGS = {
    "PurchaseOfPropertyPlantAndEquipmentInvCFIFRS",
    "PurchaseOfPropertyPlantAndEquipmentInvCF",
    "PurchaseOfPropertyPlantAndEquipmentIFRS",
}

EDINET_METRIC_TAGS = {
    "OperatingProfitLossIFRS": ("Operating income", "annual", None),
    "CashFlowsFromUsedInOperatingActivitiesIFRSSummaryOfBusinessResults": ("Operating cash flow", "annual", None),
    "ProfitLossAttributableToOwnersOfParentIFRS": ("Net income", "annual", None),
    "CapitalExpendituresOverviewOfCapitalExpendituresEtc": (
        "Capex (overview)",
        "overview_accrual",
        "Overview/accrual capital expenditures disclosure; not verified as cash-flow PP&E purchases",
    ),
    **{
        tag: (
            "Capex (cash flow)",
            "cash_flow_investing",
            "Cash purchases of property, plant and equipment (investing activities)",
        )
        for tag in EDINET_CASHFLOW_CAPEX_TAGS
    },
}


def _parse_int_amount(raw):
    if raw is None:
        return None
    text = str(raw).strip().replace(",", "")
    if not text or text in {"-", "--", "N/A", "n/a"}:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def parse_dart(payload, year, company, quarter=None):
    if payload.get("status") != "000":
        raise ValueError("DART returned no accounts")
    rows = payload.get("list")
    if not isinstance(rows, list):
        return []
    result = []
    seen = set()
    for r in rows:
        if not isinstance(r, dict):
            continue
        sj_div = r.get("sj_div")
        account_id = r.get("account_id")
        metric = DART_STATEMENT_LABELS.get((sj_div, account_id))
        # Interim cash flow statements can be cumulative. Never treat YTD as a quarter.
        if quarter in (2, 3) and sj_div == "CF":
            continue
        if not metric or not r.get("currency") or not r.get("rcept_no"):
            continue
        value = _parse_int_amount(r.get("thstrm_amount"))
        if value is None:
            continue
        dedup_key = (metric, year, r["currency"])
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        entry = dict(
            company=company,
            metric=metric,
            period=f"{year} Q{quarter}" if quarter else year,
            unit=r["currency"],
            value=value,
            filing=r["rcept_no"],
            basis="quarterly" if quarter else "annual",
            statement=sj_div,
        )
        if metric == "Capex":
            entry["note"] = "Cash purchases of property, plant and equipment (investing activities)"
        result.append(entry)
    by_metric = {row["metric"]:row for row in result}
    for a,b,label in [("Gross profit","Revenue","Gross margin"), ("Operating cash flow","Capex","FCF")]:
        if a in by_metric and b in by_metric:
            x,y = by_metric[a],by_metric[b]
            if x["filing"] != y["filing"] or x["unit"] != y["unit"]:
                continue
            if label == "Gross margin" and y["value"] > 0:
                result.append(dict(x, metric=label, calculated=True, unit="%", value=100*x["value"]/y["value"]))
            elif label == "FCF":
                result.append(dict(x, metric=label, calculated=True, value=x["value"]-abs(y["value"])))
    return result


def parse_edinet(payload, document):
    result = []
    with ZipFile(io.BytesIO(payload)) as archive:
        for entry in archive.infolist():
            if not entry.filename.lower().endswith(".csv") or "jpcrp" not in entry.filename.lower():
                continue
            if entry.file_size > 32_000_000:
                raise ValueError("Oversize EDINET CSV")
            rows = list(csv.reader(io.StringIO(archive.read(entry).decode("utf-16")), delimiter="\t"))
            facts = {(r[0].split(":")[-1], r[2]): r[-1] for r in rows if len(r) >= 9}
            if not any(k[0] == "EDINETCodeDEI" and val == "E35948" for k, val in facts.items()):
                continue
            end = next((v for k, v in facts.items() if k[0] == "CurrentFiscalYearEndDateDEI"), None)
            if not end:
                continue
            seen = set()
            for r in rows:
                if len(r) < 9 or r[2] != "CurrentYearDuration" or "JPY" not in r:
                    continue
                tag = r[0].split(":")[-1]
                if tag in EDINET_REVENUE_TAGS:
                    metric, basis, note = "Revenue", "annual", None
                elif tag in EDINET_METRIC_TAGS:
                    metric, basis, note = EDINET_METRIC_TAGS[tag]
                else:
                    continue
                if metric in seen:
                    continue
                value = _parse_int_amount(r[-1])
                if value is None:
                    continue
                seen.add(metric)
                item = dict(
                    company="Kioxia",
                    metric=metric,
                    period=end,
                    unit="JPY",
                    value=value,
                    filing=document,
                    basis=basis,
                )
                if note:
                    item["note"] = note
                result.append(item)
            if result:
                return result
    return result


def find_latest_edinet_doc(
    list_payload,
    *,
    edinet_code: str = "E35948",
    doc_type_code: str = "120",
) -> str | None:
    """Return the latest valid EDINET document ID (``S[A-Z0-9]{7}``) matching the issuer and doc type.

    Skips withdrawn/non-matching records and picks the entry with the most recent
    ``submitDateTime`` (falling back to ``periodEnd`` and then ``docID`` for deterministic ordering).
    """
    if not isinstance(list_payload, dict):
        return None
    results = list_payload.get("results")
    if not isinstance(results, list):
        return None
    candidates: list[tuple[str, str, str]] = []
    target_code = str(edinet_code).strip().upper()
    target_type = str(doc_type_code).strip()
    for row in results:
        if not isinstance(row, dict):
            continue
        if str(row.get("edinetCode") or "").strip().upper() != target_code:
            continue
        if str(row.get("docTypeCode") or "").strip() != target_type:
            continue
        if str(row.get("withdrawalStatus") or "0").strip() not in {"", "0"}:
            continue
        doc_id = str(row.get("docID") or "").strip()
        if not EDINET_DOC_ID_RE.fullmatch(doc_id):
            continue
        submit_ts = str(row.get("submitDateTime") or "").strip()
        period_end = str(row.get("periodEnd") or "").strip()
        candidates.append((submit_ts, period_end, doc_id))
    if not candidates:
        return None
    candidates.sort()
    return candidates[-1][2]


def keyed_filings(client, writer, output):
    current = datetime.now(UTC).year
    jobs = []
    if os.getenv("KR_DART_API_KEY"):
        for corp, company in [("00126380", "Samsung Electronics"), ("00164779", "SK hynix")]:
            for year in range(current-3, current+1):
                if year >= current-1:
                    for quarter, report in enumerate(("11013", "11012", "11014"), 1):
                        if year == current and quarter*3 >= datetime.now(UTC).month:
                            continue
                        jobs.append(("filings_kr_dart", f"{corp}_{year}_q{quarter}",
                                     "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",
                                     dict(crtfc_key=os.environ["KR_DART_API_KEY"], corp_code=corp,
                                          bsns_year=str(year), reprt_code=report, fs_div="CFS"), company))
                if year == current:
                    continue
                jobs.append(("filings_kr_dart", f"{corp}_{year}", "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",
                             dict(crtfc_key=os.environ["KR_DART_API_KEY"], corp_code=corp, bsns_year=str(year),
                                  reprt_code="11011", fs_div="CFS"), company))
    doc = os.getenv("JP_EDINET_DOCUMENT_ID", "")
    if os.getenv("JP_EDINET_API_KEY") and not doc:
        # Search the annual filing window for the March year-end issuer.
        now = datetime.now(UTC).date()
        june = now.year if now.month >= 6 else now.year - 1
        for offset in range(35):
            day = now.replace(year=june, month=7, day=5) - timedelta(days=offset)
            if day > now or day.weekday() >= 5:
                continue
            try:
                response = client.get("https://api.edinet-fsa.go.jp/api/v2/documents.json",
                    params={"date":day.isoformat(),"type":2,"Subscription-Key":os.environ["JP_EDINET_API_KEY"]})
                response.raise_for_status()
                doc = find_latest_edinet_doc(response.json())
                if doc:
                    break
            except (ValueError, httpx.HTTPError):
                break
        if not doc:
            output["unavailable"].append(["Kioxia", "No verified annual document"])
    if os.getenv("JP_EDINET_API_KEY") and re.fullmatch(r"S[A-Z0-9]{7}", doc or ""):
        jobs.append(("filings_jp_edinet", doc, "https://api.edinet-fsa.go.jp/api/v2/documents/" + doc,
                     {"type": 5, "Subscription-Key": os.environ["JP_EDINET_API_KEY"]}, "Kioxia"))
    for source, key, url, params, company in jobs:
        try:
            response = client.get(url, params=params)
            if response.status_code != 200:
                raise ValueError("Invalid HTTP status")
            stamp = datetime.now(UTC).isoformat()
            jp = source == "filings_jp_edinet"
            rows = parse_edinet(response.content, key) if jp else parse_dart(response.json(), params["bsns_year"], company,
                {"11013":1,"11012":2,"11014":3}.get(params["reprt_code"]))
            if not rows:
                raise ValueError("No matching disclosure")
            writer.write(source_id=source, vintage=output["vintage"], artifact_id=key,
                         ext="zip" if jp else "json", payload=response.content, url=url,
                         params={k:v for k,v in params.items() if "key" not in k.lower()},
                         http_status=200, retrieved_at=stamp)
            for row in rows:
                output["financials"].append(dict(**row, url=url, source=source, retrieved=stamp,
                                                 vintage=output["vintage"]))
        except (ValueError, KeyError, BadZipFile, httpx.HTTPError) as exc:
            output["unavailable"].append([company, type(exc).__name__])
