"""Validate Japan's 2007–2016 native partner evidence against Values by Commodity."""
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
import unicodedata

import httpx
import pyarrow.parquet as pq

from scripts.review_japan import commodity_file
from scripts.watch_publications import build_default_registry, fetch
from memory_intel.ingestion.base import check_global_gate
from memory_intel.orchestration.jp_world import parse_values
from memory_intel.orchestration.national import JP_MEMORY

# Japan Customs https://www.customs.go.jp/toukei/info/tsdl_e.htm
# e-Stat national Values by Commodity, Section XVI, fixed monthly reports.
PDF = {
    ("2007-01", "export"): "000002101733",
    ("2007-01", "import"): "000002101755",
    ("2007-02", "export"): "000002104536",
    ("2007-02", "import"): "000002104558",
    ("2007-03", "export"): "000002107746",
    ("2007-03", "import"): "000002107768",
    ("2007-04", "export"): "000002110497",
    ("2007-04", "import"): "000002110519",
    ("2007-05", "export"): "000002113688",
    ("2007-05", "import"): "000002113710",
    ("2007-06", "export"): "000002116154",
    ("2007-06", "import"): "000002116176",
    ("2007-07", "export"): "000002119102",
    ("2007-07", "import"): "000002119124",
    ("2007-08", "export"): "000002122167",
    ("2007-08", "import"): "000002122189",
    ("2007-09", "export"): "000002125048",
    ("2007-09", "import"): "000002125070",
    ("2007-10", "export"): "000002127623",
    ("2007-10", "import"): "000002127645",
    ("2007-11", "export"): "000002130936",
    ("2007-11", "import"): "000002130958",
    ("2007-12", "export"): "000002133160",
    ("2007-12", "import"): "000002133182",
    ("2008-01", "export"): "000002524243",
    ("2008-01", "import"): "000002524265",
    ("2008-02", "export"): "000002524893",
    ("2008-02", "import"): "000002524915",
    ("2008-03", "export"): "000002525151",
    ("2008-03", "import"): "000002525173",
    ("2008-04", "export"): "000002525776",
    ("2008-04", "import"): "000002525798",
    ("2008-05", "export"): "000002526592",
    ("2008-05", "import"): "000002526614",
    ("2008-06", "export"): "000002527525",
    ("2008-06", "import"): "000002527547",
    ("2008-07", "export"): "000002528587",
    ("2008-07", "import"): "000002528609",
    ("2008-08", "export"): "000002530085",
    ("2008-08", "import"): "000002530107",
    ("2008-09", "export"): "000002530772",
    ("2008-09", "import"): "000002530794",
    ("2008-10", "export"): "000002534380",
    ("2008-10", "import"): "000002534402",
    ("2008-11", "export"): "000002531473",
    ("2008-11", "import"): "000002531495",
    ("2008-12", "export"): "000002532100",
    ("2008-12", "import"): "000002532122",
}
CSV = {
    (2009, "export"): "000007064292",
    (2009, "import"): "000007064293",
    (2010, "export"): "000008622909",
    (2010, "import"): "000008622910",
    (2011, "export"): "000012679369",
    (2011, "import"): "000012679370",
    (2012, "export"): "000018862158",
    (2012, "import"): "000018862159",
    (2013, "export"): "000023618924",
    (2013, "import"): "000023618925",
    (2014, "export"): "000028156985",
    (2014, "import"): "000028156986",
    (2015, "export"): "000031362183",
    (2015, "import"): "000031362184",
    (2016, "export"): "000031528656",
    (2016, "import"): "000031528657",
}


def pdf_cells(text):
    cells = {}
    for line in unicodedata.normalize("NFKC", text).splitlines():
        line = re.sub(r"8542\s*\.\s*32\s*[-−\u2010]\s*(?=\d{3})", "8542.32-", line)
        match = re.search(r"8542\.32-(\d{3})\s+NO\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\b", line)
        if not match:
            if "8542.32-" in line:
                raise ValueError("Unexpected PDF columns " + re.sub(r"\d+", "#", line)[:180])
            continue
        code = "854232" + match[1]
        if code in cells:
            raise ValueError("Repeated PDF memory code")
        cells[code] = int(match[3]) * 1000, int(match[5]) * 1000
    if not cells:
        sample = next((line for line in text.splitlines() if "8542" in line), text[:140])
        raise ValueError(f"Missing PDF memory lines ({len(text)} chars) " +
                         repr(re.sub(r"\d+", "#", sample[:160])))
    return cells


def compare(rows, world):
    sums = defaultdict(int)
    for r in rows:
        if r["currency"] != "JPY" or r["source_id"] != "trade_jp_estat" or not r["native_code"].startswith("854232"):
            raise ValueError("Invalid partner evidence")
        sums[r["month"], r["flow"], "854232"] += r["amount"]
    return {f"{key[0]}-{key[1]}": "missing" if key not in world or key not in sums
            else "exact" if sums[key] == world[key] else "different"
            for key in sorted(sums.keys() | world.keys())}


def compare_codes(year, rows, native):
    """Check the complete schedule, including reported zero and grouped territories."""
    expected = {(f"{year}-{i:02d}", flow, code) for i in range(1, 13)
                for flow, codes in JP_MEMORY.items() for code in codes}
    sums = defaultdict(int)
    labels = defaultdict(set)
    for row in rows:
        key = row["month"], row["flow"], row["native_code"]
        sums[key] += row["amount"]
        labels["-".join(key[1:])].add(row["native_label"])
    checks = {}
    for k in sorted(expected | sums.keys() | native.keys()):
        checks["-".join(k)] = ("unexpected" if k not in expected else
                               "missing" if k not in sums or k not in native else
                               "exact" if sums[k] == native[k] else "different")
    return checks, {k: sorted(v) for k, v in sorted(labels.items())}


def check_year(client, year, rows):
    world, native, sources = {}, {}, []
    for flow in ("export", "import"):
        if year >= 2009:
            file_id = CSV[year, flow]
            raw = commodity_file(client, file_id)
            sources.append(dict(file=file_id, flow=flow, sha256=hashlib.sha256(raw).hexdigest()))
            world.update(parse_values(raw, year, flow, ["854232"], 12))
            native.update(parse_values(raw, year, flow, ["854232"], 12, by_code=True))
            continue
        cumulative = Counter()
        for i in range(1, 13):
            month = f"{year}-{i:02d}"
            file_id = PDF[month, flow]
            raw = fetch(client, "https://www.e-stat.go.jp/en/stat-search/file-download",
                        dict(fileKind="2", statInfId=file_id))
            if not raw.startswith(b"%PDF"):
                raise ValueError("Expected PDF")
            text = subprocess.run(["pdftotext", "-layout", "-", "-"], input=raw,
                                  capture_output=True, timeout=30, check=True).stdout.decode()
            fields = pdf_cells(text)
            for code, (value, year_to_date) in fields.items():
                native[month, flow, code] = value
                cumulative[code] += value
                if cumulative[code] != year_to_date:
                    raise ValueError(f"Cumulative mismatch {month} {flow} {code}")
            world[month, flow, "854232"] = sum(v for v, _ in fields.values())
            sources.append(dict(file=file_id, month=month, flow=flow, codes=sorted(fields),
                                sha256=hashlib.sha256(raw).hexdigest()))
    codes, labels = compare_codes(year, rows, native)
    return dict(sources=sources, checks=compare(rows, world), codes=codes, labels=labels)


def main():
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if registry.get_source_config("trade_jp_estat").is_blocked:
        raise PermissionError("Source disabled")
    root = Path("jp-private/candidate")
    manifest = json.loads((root / "manifest.json").read_text())
    report = {}
    failed = False
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        for year in range(2007, 2017):
            path = root / f"jp_{year}.parquet"
            if hashlib.sha256(path.read_bytes()).hexdigest() != manifest["years"][str(year)]["sha256"]:
                raise ValueError("Invalid evidence digest")
            try:
                result = check_year(client, year, pq.read_table(path).to_pylist())
                counts = Counter(result["checks"].values())
                details = Counter(result["codes"].values())
                print(year, dict(counts), dict(details), flush=True)
                failed |= details != {"exact": 156} or any(len(v) != 1 for v in result["labels"].values())
                failed |= counts != {"exact": 24}
                report[year] = result
            except ValueError as exc:
                print(year, str(exc), flush=True)
                failed = True
                report[year] = dict(error=str(exc))
    Path("commodity.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    if failed:
        raise SystemExit("Commodity verification incomplete")


if __name__ == "__main__":
    main()
