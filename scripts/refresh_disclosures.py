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
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv

import httpx

from memory_intel.orchestration.disclosures import SCHEMA_VERSION, load_disclosures
from memory_intel.orchestration.twse import (
    INCOME_URL, TWSE_COMPANIES, amount as _num, exchange_date as _roc_date,
    statement_period as _period, income_records,
)
from memory_intel.orchestration.tpex import fetch_phison, period as revenue_month

TWSE_URLS = {
    "income": INCOME_URL,
    "balance": "https://openapi.twse.com.tw/v1/opendata/t187ap07_L_ci",
    "monthly": "https://openapi.twse.com.tw/v1/opendata/t187ap05_L",
}
SK_URL = "https://news.skhynix.com/en/wp-json/wp/v2/posts"


def _clean_url(url: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, p.path, "", ""))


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
        if kind == "income":
            rows.extend(income_records(payload, retrieved))
            continue
        for item in payload:
            code = str(item.get("公司代號", "")).strip()
            if code not in TWSE_COMPANIES or code == "8299":
                continue
            company, company_id = TWSE_COMPANIES[code]
            source_date = _roc_date(item.get("出表日期"))
            period, basis = _period(item)
            if kind == "balance" and period:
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


def _sk_period(label: str, published: str) -> tuple[str | None, str | None]:
    """A dated fiscal label or slug, never the publication year by itself."""
    match = re.search(r"(?<![a-z0-9])(?:(?:([1-4])q|q([1-4]))|fy)[ _-]*(20[0-9]{2}|[0-9]{2})(?![0-9])",
                      label.lower())
    if not match:
        return None, None
    year = 2000 + int(match[3][-2:])
    q = match[1] or match[2]
    month = int(q or 4) * 3
    return f"{year}-{month:02d}-{calendar.monthrange(year, month)[1]}", "quarter" if q else "annual"


def _sk_cells(table):
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, flags=re.I | re.S):
        yield [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
               for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.I | re.S)]


def _sk_table(table, published):
    # The issuer sometimes puts the unit in a full-width row above the period.
    rows = list(_sk_cells(table))
    heading = " ".join(cell for row in rows[:2] for cell in row)
    if not re.search(r"Unit\s*:\s*(?:Billion KRW|KRW Billion)\b", heading, re.I):
        return
    for cells in rows[:2]:
        if len(cells) < 2:
            continue
        if not re.fullmatch(r"(?:fy|[1-4]q|q[1-4])[ _-]*(?:20)?[0-9]{2}", cells[1], re.I):
            if not cells[1] and re.search(r"Unit\s*:", cells[0], re.I):
                continue
            return
        period, basis = _sk_period(cells[1], published)
        if period:
            break
    else:
        return
    labels = {"revenues": "Revenue", "revenue": "Revenue", "operating profit": "Operating income",
              "net income": "Net income"}
    for cells in rows:
        if len(cells) < 2 or cells[0].lower() not in labels:
            continue
        text = cells[1].replace("−", "-").strip()
        if text.startswith("(") and text.endswith(")"):
            text = "-" + text[1:-1].strip()
        if not re.fullmatch(r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,9})?", text):
            continue
        yield period, basis, labels[cells[0].lower()], int(Decimal(text.replace(",", "")) * 10**9)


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
        published = str(post.get("date") or "")[:10]
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", published):
            continue
        for table in re.findall(r"<table[^>]*>(.*?)</table>", content, flags=re.I | re.S):
            for period, basis, metric, value in _sk_table(table, published):
                if period > published:
                    continue
                records.append(dict(company="SK hynix", company_id="KR:00164779", period=period,
                                    basis=basis, metric=metric, unit="KRW", value=value, currency="KRW",
                                    source="SK hynix newsroom", url=_clean_url(str(post.get("link", SK_URL))),
                                    retrieved=retrieved, vintage=published, source_date=published,
                                    filing=str(post.get("id")), scope="consolidated issuer results"))
    by_period = {}
    for row in sorted(records, key=lambda r: r["source_date"]):
        key = (row["period"], row["basis"], row["metric"])
        old = by_period.get(key)
        if old and old["source_date"] == row["source_date"] and old["value"] != row["value"]:
            raise ValueError("Conflicting SK hynix earnings for the same reporting period")
        by_period[key] = row
    deduped = list(by_period.values())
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
        _entry("Western Digital", "US:0106040", "SEC EDGAR", "SEC_USER_AGENT", {"Western Digital"},
               "Check continuing operations after the 2025-02-21 flash separation"),
        _entry("Sandisk", "US:2023554", "SEC EDGAR", "SEC_USER_AGENT", {"Sandisk"},
               "Pre-separation flash results may overlap historical Western Digital filings"),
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
