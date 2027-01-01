"""Discover national Japanese commodity tables, without saving API envelopes."""
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata

import httpx

from scripts.watch_publications import fetch, build_default_registry
from memory_intel.ingestion.base import check_global_gate

API = "https://api.e-stat.go.jp/rest/3.0/app/json/"
STAT = "00350300"


def name(item):
    if isinstance(item, dict):
        item = item.get("$", "")
    return unicodedata.normalize("NFKC", str(item)).strip()


def catalog(get, code=STAT):
    tables = {}
    examples = {}
    position = 1
    for _ in range(50):
        response = get("getStatsList", dict(statsCode=code, startPosition=position, limit=1000))
        page = response["GET_STATS_LIST"]["DATALIST_INF"]
        entries = page["TABLE_INF"]
        for row in entries if isinstance(entries, list) else [entries]:
            title = name(row["TITLE"])
            table = row["@id"]
            stat = name(row.get("STATISTICS_NAME", ""))
            if table in ("0003313965", "0003313966") or len(examples) < 3:
                examples[table] = [stat, title]
            if not (re.search(r"(?<!別)(?<!況)品別国別表", title + " " + stat)
                    and "税関別" not in stat + title and "概況品" not in stat + title):
                continue
            if not re.fullmatch(r"\d{10}", table) or table in tables:
                raise ValueError("Unexpected or duplicate e-Stat ID")
            tables[table] = dict(title=title, updated=name(row.get("UPDATED_DATE", "")))
        following = int(page["RESULT_INF"].get("NEXT_KEY", 0) or 0)
        if not following:
            if not {"0003313965", "0003313966"} <= tables.keys():
                print("Catalog summary", len(tables), examples)
                raise ValueError("Known national commodity tables absent from catalog")
            return tables
        if following <= position:
            raise ValueError("Repeated catalog page")
        position = following
    raise ValueError("Catalog pagination limit reached")


def inspect_table(get, table):
    info = get("getMetaInfo", dict(statsDataId=table))["GET_META_INFO"]["METADATA_INF"]
    if info["TABLE_INF"]["@id"] != table:
        raise ValueError("Wrong table")
    axes = []
    for axis in info["CLASS_INF"]["CLASS_OBJ"]:
        values = axis["CLASS"]
        entries = values if isinstance(values, list) else [values]
        sample = {}
        for item in entries:
            code, label = item["@code"], name(item["@name"])
            if (axis["@id"] == "time" or re.fullmatch(r"854232\d{3}", code)
                    or re.fullmatch(r"0?\d{1,2}月[_ ]*金額", label)):
                if code in sample:
                    raise ValueError("Repeated dimension item")
                sample[code] = label
        axes.append(dict(id=axis["@id"], title=name(axis["@name"]), count=len(entries), sample=sample))
    return dict(axes=axes, sha256=hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest())


def main():
    registry = build_default_registry()
    check_global_gate(registry.app_config)
    if registry.get_source_config("trade_jp_estat").is_blocked:
        raise PermissionError("Source disabled")
    key = os.environ["JAPAN_ESTAT_APP_ID"]
    if not key:
        raise ValueError("Missing e-Stat application ID")
    with httpx.Client(timeout=120) as client:
        def get(endpoint, params):
            result = json.loads(fetch(client, API + endpoint, dict(params, appId=key, lang="J")))
            status = next(iter(result.values()))["RESULT"]["STATUS"]
            if str(status) != "0":
                raise ValueError("e-Stat response unsuccessful")
            return result

        known = get("getMetaInfo", dict(statsDataId="0003313965"))["GET_META_INFO"]["METADATA_INF"]["TABLE_INF"]
        code = known.get("STAT_NAME", {}).get("@code", STAT)
        if not re.fullmatch(r"[0-9]{8}", code):
            raise ValueError("Invalid statistics code")
        print("Reference table", code, name(known["TITLE"]))
        tables = catalog(get, code)
        for table, row in sorted(tables.items()):
            years = [int(x) for x in re.findall(r"(?:19|20)\d\d", row["title"])]
            if (years and max(years) >= 2007 and min(years) <= 2017) or not years:
                row.update(inspect_table(get, table))
                print(table, row["title"], [len(a["sample"]) for a in row["axes"]])
    output = json.dumps(dict(retrieved=datetime.now(UTC).isoformat(), tables=tables), ensure_ascii=False)
    if key in output:
        raise ValueError("Unexpected credential in metadata")
    Path("jp-catalog.json").write_text(output, encoding="utf8")


if __name__ == "__main__":
    main()
