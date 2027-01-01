"""Build a context candidate from an accepted snapshot and verified SEC comparisons."""
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import sys

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.watch_financials import SEC_ISSUERS, build_default_registry, outside_window, parse_sec, snapshot
from scripts.watch_publications import fetch

SEC = "filings_sec_edgar"


def identity(row):
    return tuple(row.get(k) or "" for k in ("company", "basis", "period", "start", "metric"))


def merge(base, rows, vintage):
    """Keep older SEC history with its original provenance and leave other sources untouched."""
    incoming = {identity(row): row for row in rows}
    if not incoming or len(incoming) != len(rows) or any(row["source"] != SEC for row in rows):
        raise ValueError("Invalid or duplicate SEC observations")
    current = {}
    for row in rows:
        fields = (*identity(row)[1:], row["unit"])
        current.setdefault(row["company"], []).append("|".join(fields))
    output = []
    seen = set()
    changes = dict(added=0, revised=0, refiled=0, historical=0, other_sources=0)
    for row in base["financials"]:
        if row["source"] != SEC:
            output.append(row)
            changes["other_sources"] += 1
            continue
        key = identity(row)
        if key in seen:
            raise ValueError("Duplicate prior SEC observation")
        seen.add(key)
        new = incoming.pop(key, None)
        if new is None:
            if "prior_filings" in row or row.get("form") or not outside_window("|".join((*key[1:], row["unit"])), current.get(key[0], [])):
                raise ValueError(f"Unexplained loss for {key[0]} {key[4]} {key[2]}")
            changes["historical"] += 1
            output.append(row)
            continue
        if "prior_filings" in row:
            old_ids = {v["filing"] for v in row["prior_filings"]} | {row["filing"]}
            new_ids = {v["filing"] for v in new.get("prior_filings", [])} | {new["filing"]}
            if old_ids - new_ids:
                raise ValueError("SEC filing history loss")
        if new["unit"] != row["unit"]:
            raise ValueError("Currency or unit changed")
        if new["value"] != row["value"]:
            changes["revised"] += 1
        elif new["filing"] != row["filing"]:
            changes["refiled"] += 1
        elif any(row.get(k) != new.get(k) for k in ("source_date", "concept", "form", "prior_filings", "cumulative_inputs", "input_filings")):
            changes["evidence_changed"] = changes.get("evidence_changed", 0) + 1
        output.append(new)
    changes["added"] = len(incoming)
    output.extend(incoming.values())
    return dict(base, vintage=vintage, financials=output, parent_vintage=base["vintage"],
                sec_changes=changes), changes


def collect(client, registry, state, vintage):
    gate = registry.app_config["gate_status"]
    if not (gate["gate_1_approved"] and gate["live_ingestion_enabled"]) or registry.get_source_config(SEC).is_blocked:
        raise PermissionError("SEC ingestion disabled")
    agent = os.environ["SEC_USER_AGENT"].strip()
    if not agent or set(state) != {cik for cik, _ in SEC_ISSUERS}:
        raise ValueError("Missing SEC identity or incomplete comparison")
    rows = []
    for cik, company in SEC_ISSUERS:
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        raw = fetch(client, url, {}, {"User-Agent": agent})
        payload = json.loads(raw)
        if int(payload["cik"]) != int(cik) or snapshot(company, payload) != state[cik]["facts"]:
            raise ValueError(f"Recheck SEC comparison for {company}")
        meta = dict(source=SEC, url=url, retrieved=datetime.now(UTC).isoformat(), vintage=vintage,
                    sha256=hashlib.sha256(raw).hexdigest())
        rows.extend(parse_sec(company, payload, meta))
    return rows


def main():
    before = json.loads(Path("baseline.json").read_text())
    state = json.loads(Path("comparison/state.json").read_text())
    vintage = datetime.now(UTC).strftime("v%Y%m%d_%H%M%S")
    with httpx.Client(timeout=90) as client:
        rows = collect(client, build_default_registry(), state, vintage)
    candidate, changes = merge(before, rows, vintage)
    print(vintage, len(candidate["financials"]), changes)
    if not any(changes.get(k) for k in ("added", "revised", "refiled", "evidence_changed")):
        return
    folder = Path("candidate/context")
    folder.mkdir(parents=True)
    (folder / f"{vintage}.json").write_text(json.dumps(candidate, allow_nan=False), encoding="utf8")
    (folder / "active.txt").write_text(vintage)


if __name__ == "__main__":
    main()
