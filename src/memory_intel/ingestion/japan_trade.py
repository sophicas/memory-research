"""Offline planning for Ministry of Finance commodity-by-country tables.

Keep source IDs as strings. Direction is encoded by the table, month by the
measure, and the calendar year by the source's time dimension.
"""
import json
import re
import unicodedata
from pathlib import Path


def trade_tables(year: int) -> tuple[str, str]:
    """Export then import, national goods tables. See docs/sources/api-directory.md for sources."""
    # National final tables. The earliest vintage also spans 2006, before HS 854232.
    if 2007 <= year <= 2010:
        return "0003228117", "0003228184"
    if 2011 <= year <= 2015:
        return "0003228118", "0003228185"
    if 2016 <= year <= 2020:
        return "0003313965", "0003313966"
    if 2021 <= year <= 2025:
        return "0003425293", "0003425294"
    if year == 2026:
        return "0004049306", "0004049326"
    raise ValueError("No verified Japanese commodity tables for this year")


def monthly_plan(metadata, table_id, month, product):
    """Resolve request filters from a saved e-Stat getMetaInfo response."""
    year, number = map(int, month.split("-"))
    products = {product} if isinstance(product, str) else set(product)
    if (table_id not in trade_tables(year) or not 1 <= number <= 12 or not products
            or any(not re.fullmatch(r"[0-9]{6}", code) for code in products)):
        raise ValueError("Invalid e-Stat year, table, month or HS6")
    info = metadata["GET_META_INFO"]["METADATA_INF"]
    if info["TABLE_INF"]["@id"] != table_id:
        raise ValueError("Metadata belongs to another table")
    matches = {"time": [], "product": [], "measure": []}
    partner = set()
    axes = info["CLASS_INF"]["CLASS_OBJ"]
    if len(axes) != 4 or len({axis["@id"] for axis in axes}) != 4:
        raise ValueError("Unexpected e-Stat dimensions")
    for dimension in axes:
        key = dimension["@id"]
        if not re.fullmatch(r"time|tab|cat[0-9]{2}|area", key):
            raise ValueError("Unknown e-Stat dimension")
        if "国" in dimension["@name"] and "品" not in dimension["@name"]:
            partner.add(key)
        entries = dimension["CLASS"]
        for item in entries if isinstance(entries, list) else [entries]:
            code = str(item["@code"])
            label = unicodedata.normalize("NFKC", item["@name"]).strip()
            if key == "time" and label in (str(year), f"{year}年"):
                matches["time"].append((key, code))
            elif key != "time" and code[:6] in products and re.fullmatch(r"[0-9]{9}", code):
                matches["product"].append((key, code))
            elif re.fullmatch(fr"0?{number}月[_ ]*金額", label):
                matches["measure"].append((key, code))
    if (len(matches["time"]) != 1 or len(matches["measure"]) != 1
            or {code[:6] for _, code in matches["product"]} != products or len(partner) != 1):
        raise ValueError("Missing or ambiguous Japanese trade dimensions")
    filters = {}
    for entries in matches.values():
        axis = entries[0][0]
        codes = sorted({code for _, code in entries})
        if (axis in filters or axis in partner or any(k != axis for k, _ in entries)
                or any(not re.fullmatch(r"[0-9]+", v) for v in codes)):
            raise ValueError("Ambiguous or invalid e-Stat codes")
        filters[axis] = ",".join(codes)
    return {"stats_data_id": table_id, "dimensions": filters}


def trade_plans(root: Path, selection: str, month: str, product: str):
    ids = trade_tables(int(month[:4]))
    if selection != "auto":
        if selection not in ids:
            raise ValueError("Table not verified for requested year")
        ids = (selection,)
    return [monthly_plan(json.loads((root / "estat_metadata" / f"{sid}.json").read_text(encoding="utf8")),
                         sid, month, product) for sid in ids]
