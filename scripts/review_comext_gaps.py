"""Recheck empty EU publication slots with single-product, single-flow controls."""
from collections import Counter, defaultdict
from datetime import UTC, datetime
import hashlib
import itertools
import json
import math
from pathlib import Path
import sys

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.watch_publications import COMEXT, REPORTERS, WATCH_CODES, build_default_registry, fetch, slot_key

FLOW = {"export": "2", "import": "1"}


def decode(payload, requested):
    """Enumerate JSON-stat coordinates independently of the ingestion adapter."""
    ids = payload["id"]
    if len(set(ids)) != len(ids) or set(ids) != set(requested) | {"partner"}:
        raise ValueError("Unexpected dimensions")
    axes = []
    for name, size in zip(ids, payload["size"], strict=True):
        index = payload["dimension"][name]["category"]["index"]
        if isinstance(index, dict):
            if sorted(index.values()) != list(range(size)):
                raise ValueError("Invalid axis positions")
            index = sorted(index, key=index.get)
        if not isinstance(index, list) or len(index) != size or len(set(index)) != size or not size:
            raise ValueError("Invalid axis")
        if name in requested and set(index) != set(requested[name]):
            raise ValueError("Incomplete or unexpected response axes")
        axes.append(index)
    total = math.prod(map(len, axes))

    def cells(data):
        if isinstance(data, list):
            if len(data) != total:
                raise ValueError("Truncated array")
            return dict(enumerate(data))
        if not isinstance(data, dict) or any(not k.isdigit() or int(k) >= total for k in data):
            raise ValueError("Invalid sparse observations")
        return {int(k): v for k, v in data.items()}

    values = cells(payload["value"])
    flags = cells(payload.get("status", {}))
    observations = defaultdict(dict)
    statuses = defaultdict(set)
    for i, coords in enumerate(itertools.product(*axes)):
        row = dict(zip(ids, coords))
        key = (row["reporter"], row["time"])
        status = flags.get(i)
        if status:
            statuses[key].add(str(status))
        if values.get(i) is None or status == ":":
            continue
        amount = float(values[i])
        if not math.isfinite(amount) or amount < 0:
            raise ValueError("Invalid amount")
        observations[key][row["partner"], row["product"]] = amount
    return observations, statuses


def review(state, months, get, codes=WATCH_CODES, reporters=REPORTERS):
    results = []
    for code in codes:
        for flow, number in FLOW.items():
            for start in range(0, len(months), 3):
                targets = {}
                controls = {}
                for month in months[start:start + 3]:
                    entries = {r: state[slot_key(code, r, flow, month)] for r in reporters}
                    empty = [r for r in reporters if entries[r]["count"] == 0]
                    if not empty:
                        continue
                    control = max(reporters, key=lambda r: entries[r]["count"])
                    if not entries[control]["count"]:
                        results.extend(dict(hs6=code, flow=flow, month=month, reporter=r,
                                            status="no_reporting_control") for r in empty)
                        continue
                    controls[month] = control
                    targets[month] = empty
                if not targets:
                    continue
                group = sorted(set(controls.values()).union(*targets.values()))
                query = dict(product=[code], flow=[number], freq=["M"], indicators=["VALUE_IN_EUROS"],
                             reporter=group, time=list(targets))
                raw = get(query)
                rows, statuses = decode(json.loads(raw), query)
                for month, missing in targets.items():
                    control = controls[month]
                    known = rows[control, month]
                    digest = hashlib.sha256(json.dumps(sorted(known.items())).encode()).hexdigest()
                    verified = state[slot_key(code, control, flow, month)] == dict(count=len(known), sha256=digest)
                    for reporter in missing:
                        key = reporter, month
                        flags = sorted(statuses[key])
                        status = ("control_mismatch" if not verified else "value_found" if rows[key]
                                  else "flagged_without_value" if flags else "source_empty")
                        results.append(dict(hs6=code, flow=flow, month=month, reporter=reporter,
                                            control=control, status=status, flags=flags, count=len(rows[key]),
                                            query=query, sha256=hashlib.sha256(raw).hexdigest()))
    return results


def mirror_review(results, state, get, reporters=REPORTERS):
    """Check the reverse declaration, never imputing it to the missing reporter."""
    groups = defaultdict(list)
    for item in results:
        if item["status"] in ("source_empty", "flagged_without_value"):
            opposite = "import" if item["flow"] == "export" else "export"
            groups[item["hs6"], opposite].append(item)
    evidence = []
    for (code, flow), gaps in groups.items():
        months = sorted({gap["month"] for gap in gaps})
        for start in range(0, len(months), 3):
            window = months[start:start + 3]
            query = dict(product=[code], flow=[FLOW[flow]], freq=["M"], indicators=["VALUE_IN_EUROS"],
                         reporter=list(reporters), time=window)
            raw = get(query)
            rows, _ = decode(json.loads(raw), query)
            proof = hashlib.sha256(raw).hexdigest()
            for month in window:
                verified = {}
                for reporter in reporters:
                    observations = rows[reporter, month]
                    digest = hashlib.sha256(json.dumps(sorted(observations.items())).encode()).hexdigest()
                    verified[reporter] = state[slot_key(code, reporter, flow, month)] == dict(
                        count=len(observations), sha256=digest)
                for gap in gaps:
                    if gap["month"] != month:
                        continue
                    target = gap["reporter"]
                    aliases = ("GR", "EL") if target == "GR" else (target,)
                    kinds = defaultdict(list)
                    for reporter in reporters:
                        if reporter == target:
                            continue
                        facts = rows[reporter, month]
                        values = [facts[p, code] for p in aliases if (p, code) in facts]
                        if not verified[reporter]:
                            kind = "comparison_changed"
                        elif len(values) > 1:
                            kind = "ambiguous_alias"
                        elif not facts:
                            kind = "reporter_unobserved"
                        elif not values:
                            kind = "partner_unobserved"
                        else:
                            kind = "reported_zero" if values[0] == 0 else "reported_positive"
                        kinds[kind].append(reporter)
                    gap["eu_mirror"] = dict(flow=flow, evidence_index=len(evidence), reporters=dict(kinds))
            evidence.append(dict(query=query, sha256=proof))
    return evidence


def mirror_counts(results):
    counts = Counter()
    for row in results:
        if "eu_mirror" in row:
            kinds = row["eu_mirror"]["reporters"]
            counts.update({k: len(v) for k, v in kinds.items()})
            counts["gaps_checked"] += 1
            if kinds.get("reported_positive"):
                counts["gaps_with_positive_mirror"] += 1
    return counts


def main():
    registry = build_default_registry()
    gate = registry.app_config["gate_status"]
    adapter = registry.create_adapter(COMEXT)
    if not (gate["gate_1_approved"] and gate["live_ingestion_enabled"]) or adapter.config.is_blocked:
        raise PermissionError("Eurostat checks disabled")
    path = Path("comparison")
    report = json.loads((path / "report.json").read_text())
    if "error" in report["sources"][COMEXT] or set(report["hs6"]) != set(WATCH_CODES):
        raise ValueError("Incomplete publication watch")
    state = json.loads((path / "state.json").read_text())
    with httpx.Client(timeout=90) as client:
        def get(query):
            return fetch(client, adapter.base_url, dict(query, lang="en"))

        results = review(state, report["months"], get)
        evidence = mirror_review(results, state, get)
    mirrors = mirror_counts(results)
    print("EU mirrors", dict(mirrors))
    counts = Counter(r["status"] for r in results)
    print(dict(counts))
    for code in WATCH_CODES:
        subset = [r for r in results if r["hs6"] == code]
        print(code, dict(Counter(r["status"] for r in subset)), dict(mirror_counts(subset)))
    Path("comext-gaps.json").write_text(json.dumps(dict(checked=datetime.now(UTC).isoformat(),
        comparison=report["checked"], endpoint=adapter.base_url, counts=counts, rows=results,
        eu_mirror_counts=mirrors, eu_mirror_queries=evidence), indent=2))
    return int(bool(counts["control_mismatch"] or counts["value_found"]
                    or mirrors["comparison_changed"] or mirrors["ambiguous_alias"]))


if __name__ == "__main__":
    sys.exit(main())
