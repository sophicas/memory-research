"""Optional interim and annual consolidated accounts. Never persist credential-bearing URLs."""
import csv
import io
import os
import re
from datetime import UTC, date, datetime, timedelta
from zipfile import BadZipFile, ZipFile

import httpx


DART_STATEMENT_LABELS = {
    ("BS", "ifrs-full_Inventories"): "Inventory",
    ("BS", "ifrs-full_CashAndCashEquivalents"): "Cash",
    ("BS", "ifrs-full_LongtermBorrowings"): "Noncurrent long-term debt",
    ("IS", "ifrs-full_GrossProfit"): "Gross profit",
    ("CIS", "ifrs-full_GrossProfit"): "Gross profit",
    ("IS", "ifrs-full_ProfitLoss"): "Net income",
    ("CIS", "ifrs-full_ProfitLoss"): "Net income",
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
        for a, b, label in [("Gross profit", "Revenue", "Gross margin"),
                            ("Operating income", "Revenue", "Operating margin"),
                            ("Operating cash flow", "Capex", "FCF")]:
            if a not in metrics or b not in metrics:
                continue
            x, y = metrics[a], metrics[b]
            base = {k:v for k,v in x.items() if k not in ("concept", "amount_field")}
            if label in {"Gross margin", "Operating margin"} and y["value"] > 0:
                result.append(dict(base, metric=label, calculated=True, unit="%", value=100*x["value"]/y["value"]))
            elif label == "FCF":
                result.append(dict(base, metric=label, calculated=True, value=x["value"]-abs(y["value"])))
    return result


# Consolidated IFRS table, page 2 of the filed report. Month precision only.
# https://disclosure2dl.edinet-fsa.go.jp/searchdocument/pdf/S100YJ18.pdf
EDINET_REVIEWED_ENDS = {
    "S100YJ18": ("2026-03", "2025-03", "2024-03", "2023-03", "2022-03"),
}


def _edinet_date(raw):
    if not raw:
        return None
    return date.fromisoformat(raw).isoformat()


def parse_edinet(payload, document, *, metadata=None):
    """Read Kioxia annual evidence, retaining only explicitly dated comparatives."""
    metadata = metadata or {}
    result = {}
    with ZipFile(io.BytesIO(payload)) as archive:
        for entry in archive.infolist():
            name = entry.filename.lower()
            if not name.endswith(".csv") or "jpcrp030000-asr" not in name:
                continue
            if entry.file_size > 32_000_000:
                raise ValueError("Oversize EDINET CSV")
            rows = list(csv.reader(io.StringIO(archive.read(entry).decode("utf-16")), delimiter="\t"))
            dei = {}
            for r in rows:
                if len(r) < 9:
                    continue
                tag = r[0].split(":")[-1]
                if tag.endswith("DEI") and r[-1]:
                    dei.setdefault(tag, set()).add(r[-1])
            if dei.get("EDINETCodeDEI") != {"E35948"}:
                continue

            def fiscal_date(tag, key=None):
                values = set(dei.get(tag, set()))
                if key and metadata.get(key):
                    values.add(metadata[key])
                if len(values) > 1:
                    raise ValueError("Conflicting EDINET dates")
                return _edinet_date(next(iter(values), None))

            end = fiscal_date("CurrentFiscalYearEndDateDEI", "periodEnd")
            if not end or not dei.get("CurrentFiscalYearEndDateDEI"):
                continue
            start = fiscal_date("CurrentFiscalYearStartDateDEI", "periodStart")
            filed = _edinet_date((metadata.get("submitDateTime") or "")[:10])
            if (start and start > end) or (filed and filed < end):
                raise ValueError("Invalid EDINET fiscal interval")
            periods = {"CurrentYearDuration": (start, end)}
            prior_end = fiscal_date("PreviousFiscalYearEndDateDEI")
            prior_start = fiscal_date("PreviousFiscalYearStartDateDEI")
            if prior_end:
                if prior_end >= (start or end) or (prior_start and prior_start > prior_end):
                    raise ValueError("Overlapping EDINET fiscal intervals")
                periods["Prior1YearDuration"] = (prior_start, prior_end)
            reviewed = EDINET_REVIEWED_ENDS.get(document, ())
            if reviewed and end[:7] == reviewed[0] and (start == "2025-04-01" or filed == "2026-06-24"):
                for year_offset, month in enumerate(reviewed[1:], 1):
                    context = f"Prior{year_offset}YearDuration"
                    if context in periods and periods[context][1][:7] != month:
                        raise ValueError("EDINET comparison disagrees with reviewed fiscal month")
                    periods.setdefault(context, (None, month))
            for r in rows:
                if len(r) < 9 or r[2] not in periods or "JPY" not in r[6:-1]:
                    continue
                if r[4].strip().lower() in {"個別", "非連結", "nonconsolidated", "non-consolidated"}:
                    continue
                tag = r[0].split(":")[-1]
                if tag in EDINET_REVENUE_TAGS:
                    metric, basis, note = "Revenue", "annual", None
                elif tag in EDINET_METRIC_TAGS:
                    metric, basis, note = EDINET_METRIC_TAGS[tag]
                else:
                    continue
                value = _parse_int_amount(r[-1])
                if value is None:
                    continue
                first, last = periods[r[2]]
                item = dict(company="Kioxia", metric=metric, period=last, start=first, unit="JPY",
                            value=value, filing=document, basis=basis, concept=tag, context=r[2],
                            scope="consolidated reported accounts", source_date=filed, form="120")
                if note:
                    item["note"] = note
                key = (metric, last)
                if key in result and result[key]["value"] != value:
                    raise ValueError("Conflicting EDINET values")
                result.setdefault(key, item)
    return list(result.values())


def _edinet_history(rows):
    """Attach previous evidence without adding duplicate economic observations."""
    groups = {}
    for r in rows:
        groups.setdefault((r["metric"], r["period"][:7], r["basis"], r["unit"], r["scope"]), []).append(r)
    for versions in groups.values():
        ends = {r["period"] for r in versions if len(r["period"]) == 10}
        if len(ends) > 1:
            raise ValueError("Conflicting EDINET year ends")
        if len({r["start"] for r in versions if r["start"]}) > 1:
            raise ValueError("Conflicting EDINET fiscal starts")
        versions.sort(key=lambda r: (r["source_date"] or "", r["context"] == "Prior1YearDuration"))
        if len(versions) > 1 and (any(not r["source_date"] for r in versions) or
                                  len({r["source_date"] for r in versions}) != len(versions)):
            raise ValueError("Ambiguous EDINET filing order")
        evidence = [{k: r[k] for k in ("filing", "source_date", "form", "concept", "value", "context")}
                    for r in versions[:-1]]
        yield dict(versions[-1], period=next(iter(ends), versions[-1]["period"]), prior_filings=evidence)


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


def _dart_flow_quarters(reports):
    """One issuer and business year. Only explicitly cumulative interim flows qualify."""
    result = []
    for q in (2, 3, 4):
        current = reports.get(q, [])
        prior = reports.get(q - 1, [])
        derived = {}
        metrics = ["Capex", "Operating cash flow"]
        if q == 4:
            metrics.extend(["Revenue", "Gross profit", "Operating income", "Net income"])
        for metric in metrics:
            if any(r["metric"] == metric and r["basis"] == "quarterly" for r in current):
                continue
            def select(rows, basis):
                matches = [r for r in rows if r["metric"] == metric and r["basis"] == basis]
                return matches[0] if len(matches) == 1 else None
            a = select(current, "annual" if q == 4 else "ytd")
            b = select(prior, "quarterly" if q == 2 else "ytd")
            if not a or not b or a["filing"] == b["filing"]:
                continue
            if any(a[k] != b[k] for k in ("company", "scope", "unit", "concept", "source", "vintage")):
                continue
            if q == 4 and (a["amount_field"] != "thstrm_amount" or b["amount_field"] != "thstrm_add_amount"):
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
        revenue = derived.get("Revenue")
        if revenue and revenue["value"] > 0:
            chain = [r["filing"] for r in revenue["cumulative_inputs"]]
            for numerator, label in [("Gross profit", "Gross margin"), ("Operating income", "Operating margin")]:
                profit = derived.get(numerator)
                if (profit and profit["unit"] == revenue["unit"]
                        and [r["filing"] for r in profit["cumulative_inputs"]] == chain):
                    base = {k: v for k, v in profit.items()
                            if k not in ("concept", "cumulative_inputs", "amount_field")}
                    result.append(dict(base, metric=label, input_filings=chain, unit="%",
                                       value=100 * profit["value"] / revenue["value"]))
        cash = derived.get("Operating cash flow")
        capex = derived.get("Capex")
        if cash and capex and cash["unit"] == capex["unit"]:
            chain = [v["filing"] for v in cash["cumulative_inputs"]]
            if chain == [v["filing"] for v in capex["cumulative_inputs"]]:
                base = {k: v for k, v in cash.items() if k not in ("concept", "cumulative_inputs")}
                result.append(dict(base, metric="FCF", input_filings=chain, value=cash["value"]-abs(capex["value"])))
    return result


def _edinet_documents(client, now, start_year, unavailable):
    """Issuer IR dates are lookup hints. EDINET must confirm each report."""
    explicit = os.getenv("JP_EDINET_DOCUMENT_ID", "").strip()
    if explicit:
        if EDINET_DOC_ID_RE.fullmatch(explicit):
            return {explicit: {}}
        unavailable.append(["Kioxia", "Invalid EDINET document ID"])
        return {}
    # https://www.kioxia-holdings.com/ja-jp/ir/news.html
    announced = {2025: "2025-06-26", 2026: "2026-06-24"}
    found = {}
    for year in range(now.year, max(start_year, min(announced)) - 1, -1):
        if year == now.year and now.month < 6:
            continue
        days = [date(year, 7, 5) - timedelta(days=i) for i in range(35)]
        if year in announced:
            days.insert(0, date.fromisoformat(announced[year]))
        for day in dict.fromkeys(days):
            if day > now or day.weekday() >= 5:
                continue
            try:
                response = client.get("https://api.edinet-fsa.go.jp/api/v2/documents.json",
                    params={"date":day.isoformat(), "type":2, "Subscription-Key":os.environ["JP_EDINET_API_KEY"]})
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
                    raise ValueError("Invalid EDINET index")
                doc = find_latest_edinet_doc(payload)
                if not doc:
                    continue
                row = next(r for r in payload["results"] if isinstance(r, dict) and r.get("docID") == doc)
                if (row.get("periodEnd") != f"{year}-03-31" or
                        (row.get("submitDateTime") or "")[:10] != day.isoformat() or
                        str(row.get("csvFlag", "1")) != "1"):
                    continue
                found[doc] = row
                break
            except (ValueError, httpx.HTTPError) as exc:
                unavailable.append(["Kioxia", f"EDINET index {day} {type(exc).__name__}"])
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in {401, 403, 429}:
                    return {}
                break
        else:
            unavailable.append(["Kioxia", f"No verified annual document in {year} window"])
    return found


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
    edinet_rows = []
    documents = (_edinet_documents(client, now.date(), start_year, output["unavailable"])
                 if os.getenv("JP_EDINET_API_KEY") else {})
    for doc in documents:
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
                rows = parse_edinet(response.content, key, metadata=documents[key])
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
                link = f"https://disclosure2dl.edinet-fsa.go.jp/searchdocument/pdf/{key}.pdf" if jp else url
                if not jp and re.fullmatch(r"\d{14}", str(row["filing"])):
                    link = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=" + str(row["filing"])
                row.update(url=link, source=source, retrieved=stamp, vintage=output["vintage"])
            if jp:
                edinet_rows.extend(r for r in rows if int(r["period"][:4]) >= start_year)
            else:
                output["financials"].extend(rows)
                q = DART_REPORTS.index(params["reprt_code"]) + 1
                reports.setdefault((company, params["bsns_year"]), {})[q] = rows
        except (ValueError, KeyError, BadZipFile, httpx.HTTPError) as exc:
            output["unavailable"].append([company, f"{key} {type(exc).__name__}"])
    for series in reports.values():
        output["financials"].extend(_dart_flow_quarters(series))

    try:
        history = list(_edinet_history(edinet_rows))
    except ValueError as exc:
        output["unavailable"].append(["Kioxia", str(exc)])
    else:
        output["financials"].extend(history)
