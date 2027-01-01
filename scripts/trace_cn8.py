"""Locate retained import discrepancies using fresh CN8 detail and public HS6 rows."""
from collections import Counter, defaultdict
from decimal import Decimal
from functools import partial
import json
from pathlib import Path

import httpx
import pyarrow.parquet as pq

from scripts.compare_cn8_live import URL, VINTAGE
from scripts.watch_publications import COMEXT, fetch
from scripts.stage_cn8 import months
from math import fsum
from memory_intel.orchestration.history import build_history, CN8_LABELS


def declarations(get, dates):
    page, total = 1, None
    seen = set()
    while True:
        data = json.loads(get(URL, dict(counting="declarations", source_id=COMEXT,
            hs_code="854232", flow="import", date_from=dates[0], date_to=dates[-1],
            page=page, page_size=500)))
        if total is None:
            total = data["total_count"]
        if (not total or data["snapshot_meta"]["snapshot_id"] != "history:" + VINTAGE
                or data["counting"] != "declarations" or data["total_count"] != total
                or data["page"] != page or len(data["rows"]) != min(500, total-len(seen))):
            raise ValueError("Unstable production response")
        for r in data["rows"]:
            key = r["period_key"], r["reporter_code_native"], r["partner_code_native"]
            if (key in seen or key[0] not in dates or r["source_id"] != COMEXT
                    or r["flow_code"] != "import" or r["product_code_native"] != "854232"
                    or r["native_currency"] != "EUR" or r["vintage_id"] != VINTAGE or r["is_synthetic"]):
                raise ValueError("Unexpected production declaration")
            seen.add(key)
            yield key, Decimal(str(r["native_value"]))
        if len(seen) == total:
            break
        page += 1


def locate(parents, children):
    sums = defaultdict(Decimal)
    unique = set()
    for row in children:
        if row["flow"] != "import":
            continue
        key = row["month"], row["reporter"], row["partner"]
        cell = (*key, row["cn8"])
        if cell in unique:
            raise ValueError("Duplicate CN8 cell")
        unique.add(cell)
        sums[key] += Decimal(str(row["euros"]))
    for key in sorted(parents.keys() | sums.keys()):
        if key not in parents:
            status = "missing_parent"
        elif key not in sums:
            status = "missing_detail"
        elif sums[key] > parents[key]:
            status = "excess"
        elif sums[key] < parents[key]:
            status = "shortfall"
        else:
            continue
        yield dict(month=key[0], reporter=key[1], partner=key[2], status=status)


def verify_mix(detail, retained):
    # Do not round first. Summing the same binary floats in different orders can
    # put a half-cent on opposite sides of a rounding boundary.
    def grouped(rows):
        values = defaultdict(list)
        for row in rows:
            if row["source"] == COMEXT and row["month"] >= "2022-01":
                values[row["month"], row["flow"], row["label"]].append(row["usd"])
        return {key: fsum(cells) for key, cells in values.items()}

    a, b = grouped(detail), grouped(retained)
    if not a or a.keys() != b.keys():
        raise ValueError(f"Coverage changed: {len(a)} vs {len(b)}, {len(a.keys() ^ b.keys())} unmatched")
    differences = {key: abs(a[key]-b[key]) for key in a}
    worst = max(differences, key=differences.get)
    print("Mix check", len(a), "groups. Largest absolute difference USD", differences[worst], worst)
    if not all(delta < 0.0001 for delta in differences.values()):
        raise ValueError("Fresh detail differs from retained production mix")


def main():
    root = Path("trace")
    dates = months(2022, 2026)[:-2]
    folder = root / "cn8" / build_history(root, allow_live=True, detail=True, include_xx=False, end=dates[-1])
    details = [r for m in dates for r in pq.read_table(folder / f"panel_{m}.parquet").to_pylist()]
    mix = [dict(source=COMEXT, month=r["month"], flow=r["flow"], label=CN8_LABELS[r["cn8"]],
                usd=r["usd"]) for r in details]
    with httpx.Client(timeout=90) as client:
        get = partial(fetch, client)
        live = json.loads(get(URL.replace("trade/history", "industry/mix"), {}))
        verify_mix(mix, live["rows"])
        parents = dict(declarations(get, dates))
        cases = list(locate(parents, details))
        # Verify both sides of the public shortfall using exact monthly exchange rates.
        import csv
        rates = {r["TIME_PERIOD"]: Decimal(r["OBS_VALUE"]) for r in csv.DictReader(
            (root / "raw" / "fx_ecb" / folder.name / "eurusd.csv").read_text(encoding="utf-8-sig").splitlines())}
        delta = {k: v * rates[k[0]] for k, v in parents.items()}
        for r in details:
            if r["flow"] == "import":
                key = r["month"], r["reporter"], r["partner"]
                delta[key] = delta.get(key, Decimal(0)) - Decimal(str(r["euros"])) * rates[key[0]]
        check = json.loads(get(URL.replace("trade/history", "overview/history"),
                               dict(compact="true", date_from=dates[0], date_to=dates[-1])))
        target = check["cn8_checks"]["imports"]
        for field, sign in (("shortfall", 1), ("excess", -1)):
            amount = sum(v * sign for v in delta.values() if v * sign > 0)
            if round(amount, 2) != Decimal(str(target[field])):
                raise ValueError("Discrepancy does not reproduce production")
    report = dict(history=VINTAGE, cn8=live["cn8_vintage"], parents=len(parents),
                  checks=target, cases=cases, sources=json.loads((folder / "manifest.json").read_text())["sources"])
    Path("cn8-trace.json").write_text(json.dumps(report), encoding="utf8")
    print("CN8 gaps", len(parents), len(cases), Counter(r["status"] for r in cases))


if __name__ == "__main__":
    main()
