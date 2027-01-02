"""Read-only publication watch for separate memory, component and proxy products. Store counts and digests, never responses."""
from collections import defaultdict
from datetime import UTC, datetime
import hashlib
import json
import math
import os
from functools import partial
from pathlib import Path
import sys
import time

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from memory_intel.ingestion.japan_trade import trade_tables
from memory_intel.orchestration.jp_trade import japan_months, release_status
from memory_intel.ingestion.registry import build_default_registry
from memory_intel.orchestration.history import COMEXT, REPORTERS
from memory_intel.orchestration.asia import PRODUCTS, PROXIES
from memory_intel.orchestration.us_trade import census_month


JP = "trade_jp_estat"
WATCH_CODES = PRODUCTS + PROXIES


def slot_key(product, reporter, flow, month):
    # Preserve pre-expansion memory IC digests and their 13-month history.
    prefix = "" if product == "854232" else product + "/"
    return f"{prefix}{reporter}/{flow}/{month}"


def months(now, count):
    end = now.year * 12 + now.month - 1
    return [f"{i // 12}-{i % 12 + 1:02}" for i in range(end - count, end)]


def fetch(client, url, params, headers=None):
    for attempt in range(3):
        time.sleep(2 ** attempt)
        try:
            response = client.get(url, params=params, headers=headers)
        except httpx.TransportError:
            continue
        if response.status_code == 204:
            return b""
        if response.status_code == 200 and response.content:
            return response.content
        if response.status_code == 429:
            raise RuntimeError("quota")
        if response.status_code < 500:
            raise ValueError("unexpected response")
    raise RuntimeError("unavailable")


def collect(client, adapter, source, window, products):
    by_slot = defaultdict(dict)

    def add(month, reporter, flow, partner, code, amount):
        if month not in window or flow not in ("export", "import") or not partner:
            raise ValueError("unexpected dimensions")
        if code[:6] not in products:
            raise ValueError("unexpected product")
        slot = by_slot[slot_key(code[:6], reporter, flow, month)]
        key = (partner, code)
        if not math.isfinite(amount) or amount < 0 or key in slot:
            raise ValueError("invalid observation")
        slot[key] = amount

    if source == COMEXT:
        raw = fetch(client, adapter.base_url, dict(product=list(products), reporter=REPORTERS,
                    freq="M", time=window, indicators="VALUE_IN_EUROS", lang="en"))
        if raw and "value" not in json.loads(raw):
            raise ValueError("missing JSON-stat values")
        for r in adapter.parse(raw) if raw else []:
            if r["reporter"] not in REPORTERS or r["product"] not in products or r["freq"] != "M":
                raise ValueError("unexpected product or reporter")
            if r["value"] is not None and r.get("status_flag") != ":":
                add(r["time"], r["reporter"], {"1": "import", "2": "export"}[r["flow"]],
                    r["partner"], r["product"], float(r["value"]))
    elif source == JP:
        def load_table(table):
            raw = fetch(client, "https://api.e-stat.go.jp/rest/3.0/app/json/getMetaInfo",
                        {"appId": os.environ["JAPAN_ESTAT_APP_ID"], "statsDataId": table, "lang": "J"})
            return json.loads(raw)

        for r in japan_months(None, adapter, partial(fetch, client), window, products, load_table=load_table):
            add(r["month"], "JP", r["flow"], r["partner_native"], r["native_code"], r["amount"])
    else:
        def get(url, params, headers):
            body = fetch(client, url, params, headers)
            if body:
                matrix = json.loads(body)
                if not matrix or any(len(row) != len(matrix[0]) for row in matrix):
                    raise ValueError("invalid census response")
            return body

        for month in window:
            for product in products:
                for r in census_month(adapter, get, month, product):
                    add(month, "US", r["flow"], r["partner_native"], r["native_code"], r["amount"])
    return by_slot


def compare(previous, slots, window, reporters, product="854232"):
    changes = defaultdict(list)
    current = {}
    for reporter in reporters:
        for flow in ("export", "import"):
            for month in window:
                key = slot_key(product, reporter, flow, month)
                rows = slots.get(key, {})
                digest = hashlib.sha256(json.dumps(sorted(rows.items())).encode()).hexdigest()
                current[key] = {"count": len(rows), "sha256": digest}
                prior = previous.get(key)
                if not rows:
                    status = "lost" if prior and prior["count"] else "unobserved"
                elif prior is None:
                    status = "baseline"
                elif not prior["count"]:
                    status = "new"
                else:
                    status = "revised" if prior != current[key] else "unchanged"
                changes[status].append(key)
    return current, dict(changes)


def internal_unobserved(slots, checked, reporters, product="854232"):
    """Return unobserved slots strictly between observed months per reporter and flow."""
    ordered = sorted(checked)
    gaps = []
    for reporter in reporters:
        for flow in ("export", "import"):
            observed = [m for m in ordered if slots.get(slot_key(product, reporter, flow, m))]
            if len(observed) < 2:
                continue
            first, last = observed[0], observed[-1]
            for month in ordered:
                if first < month < last and not slots.get(slot_key(product, reporter, flow, month)):
                    gaps.append(slot_key(product, reporter, flow, month))
    return gaps


def watch(client, registry, now, previous, weekly):
    gate = registry.app_config["gate_status"]
    if not (gate["gate_1_approved"] and gate["live_ingestion_enabled"]):
        raise PermissionError("live ingestion disabled")
    window = months(now, 12 if weekly else 4)
    keep = months(now, 13)
    state = {k: v for k, v in previous.items() if k.split("/")[-1] in keep}
    report = {"checked": now.isoformat(), "months": window, "hs6": list(WATCH_CODES), "sources": {}}
    for source, reporters in [(COMEXT, REPORTERS), ("trade_us_census", ["US"]), (JP, ["JP"])]:
        result = report["sources"][source] = {}
        try:
            adapter = registry.create_adapter(source)
            if adapter.config.is_blocked:
                raise PermissionError("blocked")
            slots = {}
            if source == JP:
                years = defaultdict(list)
                skipped = result["unverified_table_months"] = []
                for month in window:
                    year = int(month[:4])
                    try:
                        trade_tables(year)
                    except ValueError:
                        skipped.append(month)
                    else:
                        years[year].append(month)
                batches = list(years.values())
                if skipped:
                    print("::warning::Unverified e-Stat tables for", ", ".join(skipped))
            else:
                batches = [window[i:i + 4] for i in range(0, len(window), 4)]
            if source == COMEXT:
                # Smaller windows for equipment and processing units, as in the history builder.
                for group, width in ((PRODUCTS, 4), (PROXIES, 3)):
                    codes = tuple(c for c in group if c in WATCH_CODES)
                    if codes:
                        for i in range(0, len(window), width):
                            slots.update(collect(client, adapter, source, window[i:i + width], codes))
            else:
                for batch in batches:
                    slots.update(collect(client, adapter, source, batch, WATCH_CODES))
            checked = [m for batch in batches for m in batch]
            candidate = {}
            by_product = result["products"] = {}
            for code in WATCH_CODES:
                current, changes = compare(previous, slots, checked, reporters, code)
                candidate.update(current)
                latest_by_flow = {
                    flow: max((m for m in checked if any(slot_key(code, r, flow, m) in slots
                                                          for r in reporters)), default=None)
                    for flow in ("export", "import")
                }
                latest = max(filter(None, latest_by_flow.values()), default=None)
                gaps = internal_unobserved(slots, checked, reporters, code)
                by_product[code] = dict(latest_observed=latest, latest_by_flow=latest_by_flow,
                                        changes=changes)
                if gaps:
                    by_product[code]["internal_unobserved"] = gaps
                if not latest or "lost" in changes or gaps:
                    if not latest:
                        result["error"] = "no observations"
                    elif "lost" in changes:
                        result["error"] = "missing previously observed data"
                    else:
                        result["error"] = "internal unobserved month"
                    result.setdefault("failed_products", []).append(code)
            if source == JP:
                result["release_notes"] = {m: release_status(m) for m in checked if release_status(m)}
            if "error" not in result:
                state.update(candidate)
        except Exception as exc:
            # HTTP exceptions may contain API credentials. Only expose the exception class.
            result["error"] = type(exc).__name__
    return state, report


def summary(report):
    """Only configured identifiers, dates and grouped counts belong in CI output."""
    lines = [
        "## Customs publication checks",
        "",
        f"{report['months'][0]} through {report['months'][-1]}. "
        "Counts refer to reporter, direction and month combinations for each product.",
        "Latest dates may cover only some reporters. An unobserved combination is not a zero.",
        "",
        "| Source | HS6 | Latest export | Latest import | Baseline | New | Revised | Unchanged | Unobserved | Lost |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    notes = []
    for source, result in report["sources"].items():
        if "error" in result:
            notes.append(f"- {source} failed. The last successful baseline remains in use.")
        if result.get("unverified_table_months"):
            notes.append(f"- {source} has unverified tables for " + ", ".join(result["unverified_table_months"]))
        for month, release in result.get("release_notes", {}).items():
            notes.append(f"- {source} {month} at publication on {release['published']} "
                         f"had {release['export']} exports and {release['import']} imports.")
        for code, product in result.get("products", {}).items():
            if product.get("internal_unobserved"):
                gap_months = ", ".join(
                    sorted({k.split("/")[-1] for k in product["internal_unobserved"]})
                )
                notes.append(f"- {source} {code} has internal unobserved month(s): {gap_months}.")
            dates = product["latest_by_flow"]
            counts = [str(len(product["changes"].get(k, [])))
                      for k in ("baseline", "new", "revised", "unchanged", "unobserved", "lost")]
            cells = [source, code, dates["export"] or "—", dates["import"] or "—", *counts]
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join([*lines, "", *notes, "", "Review publication-watch/report.json before staging changes.", ""])


def main():
    previous = Path("previous/state.json")
    before = json.loads(previous.read_text()) if previous.exists() else {}
    with httpx.Client(timeout=60) as client:
        state, report = watch(client, build_default_registry(), datetime.now(UTC), before,
                              "--weekly" in sys.argv)
    out = Path("publication-watch")
    out.mkdir(exist_ok=True)
    for name, payload in (("state", state), ("report", report)):
        (out / f"{name}.json").write_text(json.dumps(payload, indent=2))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf8") as stream:
            stream.write(summary(report))
    for source, result in report["sources"].items():
        print(source, result.get("error", "ok"), result.get("failed_products", []))
        for code, product in result.get("products", {}).items():
            print(code, product["latest_by_flow"], {k: len(v) for k, v in product["changes"].items()})
    return int(any("error" in r for r in report["sources"].values()))


if __name__ == "__main__":
    sys.exit(main())
