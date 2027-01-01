"""Optional interim and annual consolidated accounts. Never persist credential-bearing URLs."""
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


def parse_dart(payload, year, company, quarter=None, *, include_ytd=False):
    if payload.get("status") != "000":
        raise ValueError("DART returned no accounts")
    rows = payload.get("list")
    if not isinstance(rows, list):
        return []
    result = []
    seen = {}
    for r in rows:
        if not isinstance(r, dict):
            continue
        sj_div = r.get("sj_div")
        account_id = r.get("account_id")
        metric = DART_STATEMENT_LABELS.get((sj_div, account_id))
        if not metric or not r.get("currency") or not r.get("rcept_no"):
            continue
        interim = quarter in (2, 3)
        amounts = []
        if not interim or sj_div != "CF":
            amounts.append(("quarterly" if quarter else "annual", "thstrm_amount"))
        if include_ytd and interim and sj_div in {"IS", "CIS", "CF"}:
            amounts.append(("ytd", "thstrm_add_amount"))
        for basis, field in amounts:
            value = _parse_int_amount(r.get(field))
            if value is None:
                continue
            dedup_key = (metric, basis, r["currency"])
            evidence = (value, r["rcept_no"])
            if dedup_key in seen:
                if seen[dedup_key] != evidence:
                    raise ValueError("Conflicting DART values for one period")
                continue
            seen[dedup_key] = evidence
            entry = dict(
                company=company,
                metric=metric,
                period=f"{year} Q{quarter}" if quarter else year,
                unit=r["currency"],
                value=value,
                filing=r["rcept_no"],
                basis=basis, concept=account_id, amount_field=field,
                statement=sj_div,
            )
            if metric == "Capex":
                entry["note"] = "Cash purchases of property, plant and equipment (investing activities)"
            result.append(entry)
    groups = {}
    for row in result:
        groups.setdefault((row["basis"], row["unit"], row["filing"]), {})[row["metric"]] = row
    for metrics in groups.values():
        for a, b, label in [("Gross profit", "Revenue", "Gross margin"), ("Operating cash flow", "Capex", "FCF")]:
            if a not in metrics or b not in metrics:
                continue
            x, y = metrics[a], metrics[b]
            base = {k:v for k,v in x.items() if k not in ("concept", "amount_field")}
            if label == "Gross margin" and y["value"] > 0:
                result.append(dict(base, metric=label, calculated=True, unit="%", value=100*x["value"]/y["value"]))
            elif label == "FCF":
                result.append(dict(base, metric=label, calculated=True, value=x["value"]-abs(y["value"])))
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


DART_REPORTS = ("11013", "11012", "11014", "11011")


def _dart_report(payload, params, company):
    """Validate response identity before combining statements from separate requests."""
    year = params["bsns_year"]
    report = params["reprt_code"]
    quarter = DART_REPORTS.index(report) + 1
    accounts = payload.get("list") or []
    if payload.get("status") != "000" or not isinstance(accounts, list):
        raise ValueError("DART report unavailable")
    for row in accounts:
        if not isinstance(row, dict) or any(str(row.get(k)) != params[k] for k in
                                            ("corp_code", "bsns_year", "reprt_code")):
            raise ValueError("Unexpected DART report")
        if row.get("fs_div", "CFS") != "CFS":
            raise ValueError("Separate accounts returned for consolidated request")
    if len({r.get("rcept_no") for r in accounts}) != 1:
        raise ValueError("Expected a single DART filing")
    rows = parse_dart(payload, year, company, quarter if quarter < 4 else None, include_ytd=True)
    for row in rows:
        row.update(scope="consolidated reported accounts", form=report)
    return rows


def _dart_cash_quarters(reports):
    """One issuer and business year. Only explicitly cumulative interim flows qualify."""
    result = []
    for q in (2, 3, 4):
        current = reports.get(q, [])
        prior = reports.get(q - 1, [])
        derived = {}
        for metric in ("Capex", "Operating cash flow"):
            def select(rows, basis):
                matches = [r for r in rows if r["metric"] == metric and r["basis"] == basis]
                return matches[0] if len(matches) == 1 else None
            a = select(current, "annual" if q == 4 else "ytd")
            b = select(prior, "quarterly" if q == 2 else "ytd")
            if not a or not b or a["filing"] == b["filing"]:
                continue
            if any(a[k] != b[k] for k in ("company", "scope", "unit", "concept", "source", "vintage")):
                continue
            year = a["period"][:4]
            if b["period"] != f"{year} Q{q-1}" or a["period"] != (year if q == 4 else f"{year} Q{q}"):
                continue
            if metric == "Capex" and (a["value"] * b["value"] < 0 or abs(a["value"]) < abs(b["value"])):
                continue
            inputs = [dict(start=f"{year} Q1", period=r["period"], value=r["value"],
                           form=r["form"], filing=r["filing"], source_date=r.get("source_date"))
                      for r in (a, b)]
            row = dict(a, value=a["value"] - b["value"], period=f"{year} Q{q}", basis="quarterly",
                       cumulative_inputs=inputs, calculated=True)
            derived[metric] = row
            result.append(row)
        cash = derived.get("Operating cash flow")
        capex = derived.get("Capex")
        if cash and capex and cash["unit"] == capex["unit"]:
            chain = [v["filing"] for v in cash["cumulative_inputs"]]
            if chain == [v["filing"] for v in capex["cumulative_inputs"]]:
                base = {k: v for k, v in cash.items() if k not in ("concept", "cumulative_inputs")}
                result.append(dict(base, metric="FCF", input_filings=chain, value=cash["value"]-abs(capex["value"])))
    return result


def keyed_filings(client, writer, output, *, start_year=2015):
    now = datetime.now(UTC)
    jobs = []
    reports = {}
    if os.getenv("KR_DART_API_KEY"):
        for corp, company in [("00126380", "Samsung Electronics"), ("00164779", "SK hynix")]:
            for year in range(max(2015, start_year), now.year+1):
                for quarter, report in enumerate(DART_REPORTS, 1):
                    if year == now.year and quarter*3 >= now.month:
                        continue
                    key = f"{corp}_{year}" + (f"_q{quarter}" if quarter < 4 else "")
                    jobs.append(("filings_kr_dart", key, "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",
                                 dict(crtfc_key=os.environ["KR_DART_API_KEY"], corp_code=corp,
                                      bsns_year=str(year), reprt_code=report, fs_div="CFS"), company))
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
    limited = False
    for source, key, url, params, company in jobs:
        if limited and source == "filings_kr_dart":
            continue
        try:
            response = client.get(url, params=params)
            if source == "filings_kr_dart" and response.status_code in {401, 403, 429}:
                limited = True
                output["unavailable"].append(["DART", f"{key} stopped after HTTP {response.status_code}"])
                continue
            if response.status_code != 200:
                raise ValueError("Invalid HTTP status")
            stamp = datetime.now(UTC).isoformat()
            jp = source == "filings_jp_edinet"
            if jp:
                rows = parse_edinet(response.content, key)
            else:
                payload = response.json()
                if not isinstance(payload, dict):
                    raise ValueError("Invalid DART response")
                if payload.get("status") == "013":
                    output["unavailable"].append([company, f"{key} DART 013 (no records)"])
                    continue
                if payload.get("status") in {"010", "011", "012", "020"}:
                    limited = True
                    output["unavailable"].append(["DART", "Stopped after status " + payload["status"]])
                    continue
                rows = _dart_report(payload, params, company)
            if not rows:
                raise ValueError("No matching disclosure")
            writer.write(source_id=source, vintage=output["vintage"], artifact_id=key,
                         ext="zip" if jp else "json", payload=response.content, url=url,
                         params={k:v for k,v in params.items() if "key" not in k.lower()},
                         http_status=200, retrieved_at=stamp)
            for row in rows:
                link = url
                if not jp and re.fullmatch(r"\d{14}", str(row["filing"])):
                    link = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=" + str(row["filing"])
                row.update(url=link, source=source, retrieved=stamp, vintage=output["vintage"])
            output["financials"].extend(rows)
            if not jp:
                q = DART_REPORTS.index(params["reprt_code"]) + 1
                reports.setdefault((company, params["bsns_year"]), {})[q] = rows
        except (ValueError, KeyError, BadZipFile, httpx.HTTPError) as exc:
            output["unavailable"].append([company, f"{key} {type(exc).__name__}"])
    for series in reports.values():
        output["financials"].extend(_dart_cash_quarters(series))
