#!/usr/bin/env python3
"""Fetch bounded official company disclosures into ``data/disclosures``.

This command is intentionally keyless for TWSE/MOPS and SK hynix's issuer
newsroom. SEC EDGAR, Open DART REST and EDINET are reported as ``key_required``
when their local credentials are absent. No secret is ever written to a URL,
manifest, log or raw artifact.
"""
from __future__ import annotations

import argparse
import calendar
import html
import json
import math
import os
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv

import httpx

from memory_intel.orchestration.disclosures import SCHEMA_VERSION, load_disclosures
from memory_intel.orchestration.tpex import fetch_phison, period as revenue_month

TWSE_URLS = {
    "income": "https://openapi.twse.com.tw/v1/opendata/t187ap06_L_ci",
    "balance": "https://openapi.twse.com.tw/v1/opendata/t187ap07_L_ci",
    "monthly": "https://openapi.twse.com.tw/v1/opendata/t187ap05_L",
}
TWSE_COMPANIES = {"2408": ("Nanya Technology", "TW:2408"), "2344": ("Winbond Electronics", "TW:2344"),
                  "2337": ("Macronix", "TW:2337"), "8299": ("Phison", "TW:8299")}
SK_URL = "https://news.skhynix.com/en/wp-json/wp/v2/posts"


def _clean_url(url: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, p.path, "", ""))


def _num(value: object) -> float | None:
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


def _roc_date(value: object) -> str | None:
    s = re.sub(r"[^0-9]", "", str(value or ""))
    if len(s) not in (7, 8):
        return None
    try:
        year = int(s[:-4]) + (1911 if len(s) == 7 else 0)
        return date(year, int(s[-4:-2]), int(s[-2:])).isoformat()
    except ValueError:
        return None


def _period(row: dict) -> tuple[str | None, str | None]:
    year, quarter = str(row.get("年度", "")).strip(), str(row.get("季別", "")).strip()
    if not re.fullmatch(r"[0-9]{3,4}", year) or not re.fullmatch(r"0?[1-4]", quarter):
        return None, None
    y = int(year) + (1911 if len(year) == 3 else 0)
    if y < 1912:
        return None, None
    month = int(quarter) * 3
    return date(y, month, calendar.monthrange(y, month)[1]).isoformat(), "annual" if month == 12 else "ytd"


def fetch_twse(client: httpx.Client, raw_dir: Path, retrieved: str) -> tuple[list[dict], list[dict]]:
    rows: list[dict] = []
    for kind, url in TWSE_URLS.items():
        response = client.get(url)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ValueError("Expected a TWSE disclosure array")
        if response.status_code != 200:
            raise RuntimeError(f"TWSE {kind} HTTP {response.status_code}")
        (raw_dir / f"twse_{kind}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        for item in payload:
            code = str(item.get("公司代號", "")).strip()
            if code not in TWSE_COMPANIES or code == "8299":
                continue
            company, company_id = TWSE_COMPANIES[code]
            source_date = _roc_date(item.get("出表日期"))
            period, basis = _period(item)
            if kind == "income" and period:
                mapping = {"營業收入": "Revenue", "營業毛利（毛損）": "Gross profit", "營業利益（損失）": "Operating income", "本期淨利（淨損）": "Net income"}
                for key, metric in mapping.items():
                    value = _num(item.get(key))
                    if value is not None:
                        rows.append({"company": company, "company_id": company_id, "period": period, "basis": basis, "metric": metric, "unit": "TWD", "value": value * 1000, "currency": "TWD", "source": "TWSE MOPS", "url": _clean_url(url), "retrieved": retrieved, "vintage": source_date or retrieved[:10], "source_date": source_date, "filing": None, "scope": "consolidated reported accounts"})
            elif kind == "balance" and period:
                for key, metric in {"資產總計": "Total assets", "負債總計": "Total liabilities", "權益總計": "Total equity"}.items():
                    value = _num(item.get(key))
                    if value is not None:
                        rows.append({"company": company, "company_id": company_id, "period": period, "basis": "instant", "metric": metric, "unit": "TWD", "value": value * 1000, "currency": "TWD", "source": "TWSE MOPS", "url": _clean_url(url), "retrieved": retrieved, "vintage": source_date or retrieved[:10], "source_date": source_date, "filing": None, "scope": "consolidated reported accounts"})
            elif kind == "monthly":
                month = revenue_month(item.get("資料年月"))
                value = _num(item.get("營業收入-當月營收"))
                if value is not None:
                    rows.append(dict(company=company, company_id=company_id, period=month, basis="month",
                                     metric="Revenue", unit="TWD", value=value*1000, currency="TWD",
                                     source="TWSE MOPS", url=_clean_url(url), retrieved=retrieved,
                                     vintage=source_date or retrieved[:10], source_date=source_date,
                                     filing=None, scope="monthly reported revenue"))
    phison, attempts = fetch_phison(client, raw_dir, retrieved)
    if phison:
        rows.append(phison)
    coverage = []
    for name, cid in TWSE_COMPANIES.values():
        count = sum(x["company_id"] == cid for x in rows)
        coverage.append({"company": name, "company_id": cid, "source": "TPEx MOPS" if cid=="TW:8299" else "TWSE MOPS",
                         "status": "reported" if count else "unavailable",
                         "reason": ("Reported accounts" if count else "No matching issuer observations"),
                         **({"attempts": attempts} if cid == "TW:8299" else {}),
                         "record_count": count})
    return rows, coverage


def _sk_period(slug: str, published: str) -> tuple[str | None, str | None]:
    s = slug.lower()
    m = re.search(r"q([1-4])[-_](20\d{2})", s)
    if m:
        q = int(m.group(1))
        year = int(m.group(2))
        if q == 4:
            return f"{year:04d}-12-31", "annual"
        month = q * 3
        return f"{year:04d}-{month:02d}-{__import__('calendar').monthrange(year, month)[1]:02d}", "quarter"
    m = re.search(r"(?:^|-)4q(\d{2})", s)
    if m:
        return f"{2000 + int(m.group(1)):04d}-12-31", "annual"
    m = re.search(r"fy(\d{2,4})", s)
    if m:
        year = int(m.group(1)) if len(m.group(1)) == 4 else 2000 + int(m.group(1))
        return f"{year:04d}-12-31", "annual"
    # The issuer uses a few long-form fourth-quarter slugs. Their publication
    # year is an acceptable period only when the title explicitly says 4Q.
    if "fourth-quarter" in s or "4q" in s:
        year = int(published[:4])
        return f"{year:04d}-12-31", "annual"
    return None, None


def fetch_skhynix(client: httpx.Client, raw_dir: Path, retrieved: str) -> tuple[list[dict], dict]:
    params = {"search": "financial results", "per_page": 100, "_fields": "id,slug,title,date,link,content", "search_columns": "post_title", "after": "2016-12-31T00:00:00"}
    response = client.get(SK_URL, params=params)
    if response.status_code != 200:
        return [], {"company": "SK hynix", "company_id": "KR:00164779", "source": "SK hynix newsroom", "status": "unavailable", "reason": f"HTTP {response.status_code}", "record_count": 0}
    payload = response.json()
    (raw_dir / "sk_hynix_newsroom.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    records: list[dict] = []
    for post in payload:
        content = post.get("content", {}).get("rendered", "")
        if "<table" not in content.lower():
            continue
        period, basis = _sk_period(str(post.get("slug", "")), str(post.get("date", "")))
        if not period:
            continue
        for table in re.findall(r"<table[^>]*>(.*?)</table>", content, flags=re.I | re.S):
            unit_match = re.search(r"Unit\s*:\s*([^<]+)", table, flags=re.I)
            unit_text = re.sub(r"\s+", " ", html.unescape(unit_match.group(1))).strip() if unit_match else ""
            if "billion" not in unit_text.lower() or "krw" not in unit_text.lower():
                continue
            for row_html in re.findall(r"<tr[^>]*>(.*?)</tr>", table, flags=re.I | re.S):
                cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, flags=re.I | re.S)]
                if len(cells) < 2:
                    continue
                label = cells[0].lower()
                metric = next((metric for needle, metric in (("revenues", "Revenue"), ("revenue", "Revenue"), ("operating profit", "Operating income"), ("net income", "Net income")) if needle in label), None)
                if metric is None:
                    continue
                value = _num(re.sub(r"[^0-9.\-]", "", cells[1]))
                if value is None:
                    continue
                source_date = str(post.get("date", ""))[:10] or retrieved[:10]
                records.append({"company": "SK hynix", "company_id": "KR:00164779", "period": period, "basis": basis, "metric": metric, "unit": "KRW", "value": value * 1_000_000_000, "currency": "KRW", "source": "SK hynix newsroom", "url": _clean_url(str(post.get("link", SK_URL))), "retrieved": retrieved, "vintage": source_date, "source_date": source_date, "filing": str(post.get("id")), "scope": "consolidated issuer results"})
    deduped = list({(x["period"], x["metric"]): x for x in reversed(records)}.values())
    return deduped, {"company": "SK hynix", "company_id": "KR:00164779", "source": "SK hynix newsroom", "status": "reported" if deduped else "unavailable", "reason": "Official issuer newsroom HTTP 200; records parsed from reported KRW tables" if deduped else "No parseable reported table", "record_count": len(deduped)}


def _load_context_financials(data_root: Path | None) -> tuple[str | None, list[dict]]:
    if data_root is None:
        return None, []
    context_dir = Path(data_root) / "context"
    active_file = context_dir / "active.txt"
    if not active_file.exists():
        return None, []
    try:
        vintage = active_file.read_text(encoding="ascii").strip()
        if not vintage or "/" in vintage or "\\" in vintage or ".." in vintage:
            return None, []
        payload = json.loads((context_dir / f"{vintage}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None, []
    financials = payload.get("financials")
    if not isinstance(financials, list):
        return vintage, []
    return vintage, [row for row in financials if isinstance(row, dict)]


def build_keyed_coverage(data_root: Path | None = None, env: dict[str, str] | None = None) -> list[dict]:
    """Return coverage status rows for credential-gated issuer sources.

    Never reads or embeds credential values in returned metadata.
    """
    env_map = os.environ if env is None else env
    vintage, ctx_rows = _load_context_financials(data_root)
    ctx_ref = f"data/context/{vintage}.json" if vintage else "data/context/"

    def _entry(company: str, company_id: str, source: str, env_key: str,
               companies: set[str], extra_note: str = "") -> dict:
        suffix = f"; {extra_note}" if extra_note else ""
        if not env_map.get(env_key):
            return {
                "company": company,
                "company_id": company_id,
                "source": source,
                "status": "key_required",
                "reason": f"{env_key} is not configured{suffix}",
                "record_count": 0,
            }
        count = sum(1 for row in ctx_rows if row.get("company") in companies)
        if count > 0:
            return {
                "company": company,
                "company_id": company_id,
                "source": source,
                "status": "in_context_store",
                "reason": f"{env_key} configured; {count} record(s) stored in {ctx_ref}{suffix}",
                "record_count": count,
            }
        return {
            "company": company,
            "company_id": company_id,
            "source": source,
            "status": "configured_pending_context",
            "reason": f"{env_key} configured; no records found in {ctx_ref} (run refresh_context){suffix}",
            "record_count": 0,
        }

    return [
        _entry("Micron Technology", "US:0723125", "SEC EDGAR", "SEC_USER_AGENT", {"Micron"}),
        _entry(
            "Western Digital / Sandisk",
            "US:0106040/2023554",
            "SEC EDGAR",
            "SEC_USER_AGENT",
            {"Western Digital", "Sandisk"},
            "WDC/Sandisk separate post-2025 spin-off; do not sum FY2023-FY2025 carve-out overlap",
        ),
        _entry("Samsung Electronics", "KR:00126380", "Open DART", "KR_DART_API_KEY", {"Samsung Electronics"}),
        _entry("Kioxia Holdings", "JP:E35948", "EDINET", "JP_EDINET_API_KEY", {"Kioxia"}),
    ]


def merge_taiwan(previous, current, coverage):
    """Retain earlier TW observations while keeping the refresh status independent."""
    def key(r):
        return r["company_id"], r["basis"], r["period"], r["metric"]

    def index(rows):
        result = {}
        for row in rows:
            if not row["company_id"].startswith("TW:"):
                continue
            expected = "TPEx MOPS" if row["company_id"] == "TW:8299" else "TWSE MOPS"
            if row["source"] != expected or row["unit"] != "TWD" or row["currency"] != "TWD":
                raise ValueError("Unexpected Taiwan exchange or currency")
            if not math.isfinite(row["value"]) or isinstance(row["value"], bool):
                raise ValueError("Invalid Taiwan amount")
            if key(row) in result:
                raise ValueError("Duplicate Taiwan disclosure")
            result[key(row)] = row
        return result

    old, incoming = index(previous), index(current)
    merged = {key: dict(row, retained=True) for key, row in old.items()}
    for identity, row in incoming.items():
        prior = old.get(identity)
        if prior:
            if prior.get("scope") != row.get("scope"):
                raise ValueError("Taiwan disclosure scope changed")
            before, after = prior.get("source_date"), row.get("source_date")
            if before and after and after < before:
                raise ValueError("Taiwan disclosure date regressed")
            history = list(prior.get("revisions", []))
            if row["value"] != prior["value"]:
                if not after or (before and after == before):
                    raise ValueError("Conflicting Taiwan amounts without a newer source date")
                history.append({k: prior.get(k) for k in ("value", "source_date", "retrieved", "vintage")})
            if history:
                row = dict(row, revisions=history)
            if before and not after:
                row = dict(prior, retained=True)
        merged[identity] = row
    for item in coverage:
        cid = item.get("company_id")
        if not str(cid).startswith("TW:"):
            continue
        rows = [r for r in merged.values() if r["company_id"] == cid]
        item["history_count"] = len(rows)
        item["retained_count"] = sum(bool(r.get("retained")) for r in rows)
        item["latest_by_basis"] = {basis: max(r["period"] for r in rows if r["basis"] == basis)
                                   for basis in sorted({r["basis"] for r in rows})}
    return [*merged.values(), *(r for r in current if not r["company_id"].startswith("TW:"))]


def prior_records(root):
    path = root / "disclosures" / "active.json"
    if not path.exists():
        return []
    original = json.loads(path.read_text(encoding="utf8"))
    validated = load_disclosures(root)
    if not validated.get("vintage") or len(validated["records"]) != len(original["records"]):
        raise ValueError("Refusing to replace an invalid disclosure history")
    return validated["records"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("data"))
    parser.add_argument("--baseline", type=Path, help="Accepted data root for Taiwan disclosure history")
    args = parser.parse_args()
    previous = prior_records(args.root)
    if args.baseline and args.baseline.resolve() != args.root.resolve():
        baseline = prior_records(args.baseline)
        if baseline:
            # A resumed candidate can have newer corrections than its original
            # baseline. Use the baseline only to recover absent observations.
            def identity(row):
                return tuple(row[k] for k in ("company_id", "basis", "period", "metric"))
            present = {identity(row) for row in previous}
            previous.extend(row for row in baseline if identity(row) not in present)
    load_dotenv(ROOT / ".env", interpolate=False)
    retrieved = datetime.now(UTC).replace(microsecond=0).isoformat()
    vintage = retrieved.replace("+00:00", "Z").replace(":", "").replace("-", "")
    out_dir = args.root / "disclosures"
    raw_dir = args.root / "raw" / f"disclosures_twse_{vintage}"
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=45, headers={"User-Agent": "memory-intel-disclosures/1.0"}) as client:
        records, coverage = fetch_twse(client, raw_dir, retrieved)
        sk_records, sk_coverage = fetch_skhynix(client, raw_dir, retrieved)
        records.extend(sk_records)
        coverage.append(sk_coverage)
    coverage.extend(build_keyed_coverage(data_root=args.root))
    records = merge_taiwan(previous, records, coverage)
    manifest = {"schema_version": SCHEMA_VERSION, "vintage": vintage, "data_label": "REAL_PARTIAL" if records else "UNAVAILABLE", "records": records, "coverage": coverage}
    tmp = out_dir / f"active.{os.getpid()}.tmp"
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(tmp, out_dir / "active.json")
    print(json.dumps({"vintage": vintage, "records": len(records), "coverage": coverage}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
