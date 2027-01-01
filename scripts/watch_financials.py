"""Compare SEC issuer facts without publishing statements or changing the active vintage."""
from datetime import UTC, date, datetime
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.context import LAM_PURCHASES, LAM_RESIDUAL, SEC_ISSUERS, parse_sec
from memory_intel.orchestration.sec_candidates import CANDIDATES, annual_form, review_summary


def _parser_version():
    # HTTP validators describe upstream bytes, not our interpretation of them.
    folder = Path(__file__).resolve().parents[1] / "src/memory_intel/orchestration"
    digest = hashlib.sha256()
    for path in (folder / "context.py", folder / "sec_debt.py", folder / "sec_candidates.py", Path(__file__)):
        digest.update(path.read_text(encoding="utf8").encode())
    return digest.hexdigest()


PARSER_VERSION = _parser_version()


def snapshot(company, payload):
    facts = {}
    for row in parse_sec(company, payload, {}):
        key = "|".join(row[k] or "" for k in ("basis", "period", "start", "metric", "unit"))
        if key in facts or not math.isfinite(row["value"]) or not row["filing"]:
            raise ValueError("Invalid SEC observation")
        evidence = [row.get(k) for k in ("source_date", "concept", "form", "prior_filings", "cumulative_inputs", "input_filings")]
        if "debt_inputs" in row:
            evidence.extend([row["debt_inputs"], row["includes_finance_leases"]])
        digest = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
        facts[key] = [hashlib.sha256(str(row["value"]).encode()).hexdigest(), row["filing"], digest]
    if not facts or not any("|Revenue|" in k for k in facts):
        raise ValueError("No eligible revenue")
    return facts


def outside_window(key, facts):
    basis, period, _, metric, unit = key.split("|")
    dates = [end for b, end, _, m, u in (k.split("|") for k in facts)
             if (basis, metric, unit) == (b, m, u)]
    return len(dates) >= (5 if basis == "annual" else 16) and period < min(dates)


def check(client, cik, company, old, agent):
    headers = {"User-Agent": agent}
    if old.get("facts") and old.get("concept_version") == PARSER_VERSION:
        for name, header in (("etag", "If-None-Match"), ("modified", "If-Modified-Since")):
            if old.get(name):
                headers[header] = old[name]
    for delay in (1, 2, 4):
        time.sleep(delay)
        try:
            response = client.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json", headers=headers)
        except httpx.TransportError:
            continue
        if response.status_code == 304 and len(headers) > 1:
            return old, {"status": "unchanged"}
        if response.status_code >= 500:
            continue
        response.raise_for_status()
        payload = response.json()
        if int(payload["cik"]) != int(cik):
            raise ValueError("Issuer mismatch")
        facts = snapshot(company, payload)
        prior = old.get("facts", {})
        common = facts.keys() & prior.keys()
        absent = prior.keys() - facts.keys()
        changes = {
            "added": sorted(facts.keys() - prior.keys()),
            "left_window": [],
            "missing": sorted(absent),
            "evidence_changed": sorted(k for k in common if facts[k][:2] == prior[k][:2]
                                       and facts[k][2:] != prior[k][2:]),
            "revised": sorted(k for k in common if facts[k][0] != prior[k][0]),
            "refiled": sorted(k for k in common if facts[k][0] == prior[k][0] and facts[k][1] != prior[k][1]),
        }
        if prior and not prior.keys() & facts.keys():
            raise ValueError("No comparable facts")
        status = "baseline" if not prior else "changed" if any(changes.values()) else "unchanged"
        return {"facts": facts, "full_history": True, "cash_quarters": True, "concept_version": PARSER_VERSION, "etag": response.headers.get("etag"),
                "modified": response.headers.get("last-modified")}, dict(status=status, **changes)
    raise RuntimeError("SEC unavailable")


def metric_coverage(facts, company):
    """Match flow intervals exactly. Balance-sheet observations only need an end date."""
    from collections import defaultdict

    balances = {"Inventory", "Cash", "Noncurrent long-term debt", "Total debt"}
    expected = {"Revenue", "Gross profit", "Operating income", "Net income", "Capex",
                "Operating cash flow", "FCF", "R&D"} | balances
    if company == "Lam Research":
        expected.update((LAM_PURCHASES, LAM_RESIDUAL))
    periods = defaultdict(lambda: defaultdict(set))
    for key in facts:
        basis, end, start, metric, unit = key.split("|")
        periods[basis][metric].add((start, end))
    coverage = {}
    today = datetime.now(UTC).date()
    for basis in (["annual"] if annual_form(company) == "20-F" else ["annual", "quarterly"]):
        threshold = 465 if basis == "annual" else 165
        metrics = periods[basis]
        revenue = metrics["Revenue"]
        latest = max((end for _, end in revenue), default=None)
        detail = {}
        for metric in sorted(expected | metrics.keys()):
            observed = metrics[metric]
            last = max((end for _, end in observed), default=None)
            if metric in balances:
                expected_dates = {("", end) for _, end in revenue}
            else:
                expected_dates = revenue
            missing = sorted(expected_dates - observed)
            status = ("missing" if not last else "no_revenue_reference" if not latest
                      else "behind" if last < latest else "interval_mismatch"
                      if any(end == latest for _, end in missing) else "matched")
            age = (today - date.fromisoformat(last)).days if last else None
            detail[metric] = dict(latest=last, status=status, observed=len(observed),
                                  age_days=age, stale=age > threshold if age is not None else None,
                                  comparable=len(expected_dates) - len(missing),
                                  gaps=[dict(start=start or None, end=end) for start, end in missing])
        coverage[basis] = dict(revenue_end=latest, stale_after_days=threshold, metrics=detail)
    return coverage


def watch(client, registry, previous, *, issuers=None):
    gate = registry.app_config["gate_status"]
    if not (gate["gate_1_approved"] and gate["live_ingestion_enabled"]) or registry.get_source_config(
            "filings_sec_edgar").is_blocked:
        raise PermissionError("SEC ingestion disabled")
    agent = os.environ["SEC_USER_AGENT"].strip()
    if not agent:
        raise ValueError("SEC_USER_AGENT required")
    state = previous.copy()
    report = {}
    for cik, company in (SEC_ISSUERS if issuers is None else issuers):
        try:
            state[cik], result = check(client, cik, company, previous.get(cik, {}), agent)
            facts = state[cik]["facts"]
            latest = max(k.split("|")[1] for k in facts if "|Revenue|" in k)
            age = (datetime.now(UTC).date() - date.fromisoformat(latest)).days
            # Fiscal period end plus one reporting interval and a filing grace period.
            threshold = 465 if annual_form(company) == "20-F" else 165
            report[company] = dict(result, count=len(facts), latest=latest, age_days=age,
                                   coverage=metric_coverage(facts, company),
                                   stale=age > threshold, stale_after_days=threshold)
            if result.get("missing"):
                report[company]["error"] = "previously observed facts missing"
                state[cik] = previous[cik]
        except Exception as exc:
            report[company] = {"error": type(exc).__name__}
            if isinstance(exc, httpx.HTTPStatusError):
                report[company]["http"] = exc.response.status_code
                if exc.response.status_code in (403, 429):
                    break
    return state, report


def discovery(client, registry, previous, primary_report):
    """Never mix unverified issuers with the state consumed by stage_financials."""
    issuers = [(c.cik, name) for name, c in CANDIDATES.items()]
    allowed = {cik for cik, _ in issuers}
    state = {key: value for key, value in previous.items() if key in allowed}
    report = {}
    if not any(row.get("http") in (403, 429) for row in primary_report.values()):
        state, report = watch(client, registry, state, issuers=issuers)
    for name, candidate in CANDIDATES.items():
        row = report.setdefault(name, {"status": "skipped_after_access_or_quota_response"})
        current = state.get(candidate.cik, {}) if "error" not in row and "http" not in row and row.get("count") else {}
        row.update(review_summary(candidate, current.get("facts", {})))
    return state, report


def main():
    previous = Path("previous/state.json")
    research = previous.with_name("discovery.json")
    registry = build_default_registry()
    with httpx.Client(timeout=90) as client:
        state, report = watch(client, registry, json.loads(previous.read_text()) if previous.exists() else {})
        candidates, reviews = discovery(client, registry, json.loads(research.read_text()) if research.exists() else {}, report)
    out = Path("financial-watch")
    out.mkdir(exist_ok=True)
    for name, payload in (("state", state), ("discovery", candidates),
                          ("report", {"checked": datetime.now(UTC).isoformat(), "issuers": report, "discovery": reviews})):
        (out / f"{name}.json").write_text(json.dumps(payload, indent=2))
    for company, entry in report.items():
        print(company, entry.get("status"), entry.get("latest"), entry.get("count"),
              entry.get("error", ""), entry.get("http", ""))
    for name, row in reviews.items():
        print("Research only", name, row.get("error") or row.get("status"), row["filing_check"])
    return int(any("error" in row for row in report.values()))


if __name__ == "__main__":
    sys.exit(main())
