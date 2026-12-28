"""Optional annual consolidated accounts. Never persist credential-bearing URLs."""
import csv
from datetime import datetime, timezone
import io
import os
import re
from zipfile import ZipFile, BadZipFile

import httpx


def parse_dart(payload, year, company):
    if payload.get("status") != "000":
        raise ValueError("DART returned no accounts")
    labels = {"ifrs-full_Revenue": "Revenue", "dart_OperatingIncomeLoss": "Operating income"}
    return [dict(company=company, metric=labels[r["account_id"]], period=year,
                 unit=r["currency"], value=int(r["thstrm_amount"].replace(",", "")), filing=r["rcept_no"])
            for r in payload["list"] if r.get("account_id") in labels and r.get("sj_div") in {"IS", "CIS"}
            and r.get("thstrm_amount") and r.get("currency")]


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
            if not any(k[0] == "EDINETCodeDEI" and val == "E35948" for k,val in facts.items()):
                continue
            end = next((v for k,v in facts.items() if k[0] == "CurrentFiscalYearEndDateDEI"), None)
            if not end:
                continue
            for r in rows:
                if len(r) < 9 or r[2] != "CurrentYearDuration" or "JPY" not in r:
                    continue
                if r[0].split(":")[-1] in {"RevenueIFRS", "Revenue", "NetSales", "RevenueIFRSSummaryOfBusinessResults"}:
                    result.append(dict(company="Kioxia", metric="Revenue", period=end, unit="JPY",
                                       value=int(r[-1]), filing=document))
                    return result
    return result


def keyed_filings(client, writer, output):
    year = str(datetime.now(timezone.utc).year - 1)
    jobs = []
    if os.getenv("KR_DART_API_KEY"):
        for corp, company in [("00126380", "Samsung Electronics"), ("00164779", "SK hynix")]:
            jobs.append(("filings_kr_dart", corp, "https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",
                         dict(crtfc_key=os.environ["KR_DART_API_KEY"], corp_code=corp, bsns_year=year,
                              reprt_code="11011", fs_div="CFS"), company))
    doc = os.getenv("JP_EDINET_DOCUMENT_ID", "")
    if os.getenv("JP_EDINET_API_KEY") and re.fullmatch(r"S[A-Z0-9]{7}", doc):
        jobs.append(("filings_jp_edinet", doc, "https://api.edinet-fsa.go.jp/api/v2/documents/" + doc,
                     {"type": 5, "Subscription-Key": os.environ["JP_EDINET_API_KEY"]}, "Kioxia"))
    for source, key, url, params, company in jobs:
        try:
            response = client.get(url, params=params)
            if response.status_code != 200:
                raise ValueError("Invalid HTTP status")
            stamp = datetime.now(timezone.utc).isoformat()
            jp = source == "filings_jp_edinet"
            rows = parse_edinet(response.content, key) if jp else parse_dart(response.json(), year, company)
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
