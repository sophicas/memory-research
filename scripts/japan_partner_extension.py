"""Read-only review after Candidate.finish. Keep returned evidence private."""
import json
import math
import re
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq
from scripts.review_japan import FILES, V1_CHANGE_DIGEST, change_digest
from scripts.stage_japan_partners import (
    BASE,
    EXCLUSION_DIGEST,
    VINTAGE,
    check_exclusions,
    digest,
    unique_fields,
)

# Artifact 18316208903 and local key review 0102-jp-review.json.
ADDITIONAL_DIGEST = "bb2e6ce51f0aefb9fd97ada3cd7e9a95e3ccfb1ed416534604ed88980afa3090"
REMAINING_DIGEST = "21d5a163bd4c7665c2d00dbefe1b03cc58a14ed10371f9d27ca944d15e1ec6cf"
IDENTITIES = {
    "50314": ("314_バーミュダ(英)", "BM"),
    "50325": ("325_米領バージン諸島", "VI"),
    "50520": ("520_マリ", "ML"),
    "50607": ("607_クック", "CK"),
    "50613": ("613_ソロモン", "SB"),
    "50616": ("616_ピットケルン(英)", "PN"),
    "50621": ("621_米領サモア", "AS"),
}


def _partition(rows, occupied):
    additions, remaining = [], []
    seen = set()
    for r in rows:
        month, flow = r["month"], r["flow"]
        native, amount = r["native_code"], r["amount"]
        code, label = r["partner_native"], r["partner_name"]
        if (r["reason"] != "unmapped_or_aggregate" or r.get("partner") is not None
                or r["reporter"] != "JP" or r["source_id"] != "trade_jp_estat"
                or r["currency"] != "JPY" or r.get("reexport")
                or (flow, r["valuation"]) not in (("export", "FOB"), ("import", "CIF"))
                or not isinstance(native, str) or not re.fullmatch("[0-9]{9}", native)
                or not isinstance(code, str) or not re.fullmatch("[0-9]{5}", code)
                or not isinstance(label, str) or not label.strip()
                or not isinstance(r["native_label"], str) or not r["native_label"].strip()
                or type(amount) not in (int, float) or amount < 0
                or isinstance(amount, float) and (not math.isfinite(amount) or not amount.is_integer())):
            raise ValueError("Invalid excluded Japan declaration")
        key = month, flow, native, code
        if key in seen:
            raise ValueError("Duplicate excluded Japan declaration")
        seen.add(key)
        if code not in IDENTITIES:
            remaining.append(r)
            continue
        expected, partner = IDENTITIES[code]
        if label != expected:
            raise ValueError("Unexpected archived partner label")
        if (month, flow, native[:6], partner) in occupied:
            raise ValueError("Partner conflicts with candidate panel")
        additions.append(dict(month=month, flow=flow, product=native[:6], code=code,
                              partner=partner, native_code=native, yen=int(amount)))
    check_exclusions(rows)
    changes = Counter((r["month"], r["flow"], r["product"], r["code"], r["partner"])
                      for r in additions)
    residual = Counter((r["month"], r["flow"], r["native_code"][:6],
                        r["partner_native"], r["partner_name"]) for r in remaining)
    keys = change_digest([(*k, n) for k, n in changes.items()])
    excluded = change_digest([(*k, n) for k, n in residual.items()])
    if (len(additions) != 276 or len(remaining) != 358
            or keys != ADDITIONAL_DIGEST or excluded != REMAINING_DIGEST):
        raise ValueError("Japan extension differs from archived review")
    return dict(additions=additions, remaining=remaining, additional_digest=keys,
                remaining_digest=excluded, positive=sum(r["yen"] > 0 for r in additions),
                declaration_digest=change_digest([sorted(r.items()) for r in additions]))


def review_extension(root):
    """Read the finished weekly directory without changing the candidate or its pointers."""
    root = Path(root)
    report = json.loads((root / "verification.json").read_text(), object_pairs_hook=unique_fields)
    if (report["base"] != VINTAGE or report["fx_base"] != BASE
            or not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", report["candidate"])
            or report["key_digest"] != V1_CHANGE_DIGEST
            or report["exclusion_digest"] != EXCLUSION_DIGEST
            or set(report["years"]) != {str(y) for y in FILES}):
        raise ValueError("Expected finished weekly Japan candidate")
    folder = root / "national" / report["candidate"]
    rows, occupied = [], set()
    for year, (_, _, last) in FILES.items():
        months = report["years"][str(year)]["months"]
        if set(months) != {f"{year}-{i:02}" for i in range(1, last + 1)}:
            raise ValueError("Invalid weekly months")
        for month, evidence in months.items():
            raw = evidence["excluded"]
            if any(r["month"] != month for r in raw):
                raise ValueError("Excluded declaration in wrong month")
            if not raw:
                continue
            rows.extend(raw)
            path = folder / f"panel_JP_{month}.parquet"
            if digest(path) != report["files"][path.name]:
                raise ValueError("Changed weekly panel")
            columns = ["month", "flow", "hs6", "partner"]
            for r in pq.read_table(path, columns=columns).to_pylist():
                key = tuple(r[c] for c in columns)
                if r["month"] != month or key in occupied:
                    raise ValueError("Invalid weekly panel key")
                occupied.add(key)
    result = _partition(rows, occupied)
    first = [row for year in report["years"].values()
             for month in year["months"].values() for row in month["additions"]]
    result["first_digest"] = change_digest([sorted(row.items()) for row in first])
    if result["first_digest"] != report["declaration_digest"]:
        raise ValueError("Changed original Japan declaration evidence")
    return result


# e-Stat chapter 84–85 Commodity by Country CSVs, 2017 through November 2026.
# Separate retrieval of the same Ministry series. Include explicit zero months.
CSV_FIRST = "c3315134c6d73d2de59357fa6124e2031bd9b5c98592990397d954ca3e93e9a3"
CSV_NEXT = "b89ea0595f0b3628d8f8cc0a4286b74766aafb0365f2858f70269a565e380b16"


def compare_csv(current):
    result = review_extension(current)
    if result["first_digest"] != CSV_FIRST or result["declaration_digest"] != CSV_NEXT:
        raise ValueError("Japan tariff codes or yen differ from the separate CSV review")
    return result


if __name__ == "__main__":
    import sys

    latest, = map(Path, sys.argv[1:])
    result = compare_csv(latest)
    (latest / "extension-review.json").write_text(json.dumps(result, sort_keys=True))
    print("Japan CSV matched 132 initial and 276 held declarations, 358 still excluded")
