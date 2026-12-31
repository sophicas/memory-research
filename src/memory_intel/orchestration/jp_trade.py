"""Japan MOF monthly value by national commodity and partner."""

import json
from functools import lru_cache

from memory_intel.ingestion.japan_trade import monthly_plan, trade_tables


@lru_cache(maxsize=6)
def metadata(path):
    return json.loads(path.read_text(encoding="utf8"))


def japan_month(root, adapter, get, month, hs6):
    yield from japan_months(root, adapter, get, [month], hs6)


def japan_months(root, adapter, get, months, hs6, *, load_table=None):
    """Fetch a single year of monthly measures, resolving codes independently per flow."""
    months = tuple(months)
    if not months or len({m[:4] for m in months}) != 1 or len(set(months)) != len(months):
        raise ValueError("Expected distinct months from one e-Stat year")
    month = months[0]
    products = (hs6,) if isinstance(hs6, str) else tuple(hs6)
    for flow, table in zip(("export", "import"), trade_tables(int(month[:4]))):
        meta = load_table(table) if load_table else metadata(root / "estat_metadata" / (table + ".json"))
        plan = monthly_plan(meta, table, month, products)
        axes = meta["GET_META_INFO"]["METADATA_INF"]["CLASS_INF"]["CLASS_OBJ"]
        labels = {
            axis["@id"]: {
                str(r["@code"]): r["@name"]
                for r in (axis["CLASS"] if isinstance(axis["CLASS"], list) else [axis["CLASS"]])
            }
            for axis in axes
        }
        filters = {k: v.split(",") for k, v in plan["dimensions"].items()}
        (country,) = labels.keys() - filters.keys()
        (product,) = [k for k, values in filters.items() if len(values[0]) == 9 and values[0][:6] in products]
        (measure,) = filters.keys() - {"time", product}
        by_code = {filters[measure][0]: month}
        for period in months[1:]:
            other = monthly_plan(meta, table, period, products)["dimensions"]
            if any(other[k] != plan["dimensions"][k] for k in ("time", product)) or other[measure] in by_code:
                raise ValueError("Inconsistent Japanese monthly measures")
            by_code[other[measure]] = period
        filters[measure] = list(by_code)
        plan["dimensions"][measure] = ",".join(by_code)
        position = 1
        while True:
            raw = get(*adapter.build_request(**plan, start_position=position))
            records = adapter.parse(raw)
            for row in records:
                dims = row["dimensions"]
                if row["stats_data_id"] != table or any(dims[k] not in v for k, v in filters.items()):
                    raise ValueError("Mismatched e-Stat dimensions")
                if row["value"] is None:
                    continue
                scale = {"千円": 1000, "円": 1, "Thousand yen": 1000}.get(row["unit"])
                if scale is None:
                    raise ValueError("Unknown e-Stat currency unit")
                yield dict(
                    month=by_code[dims[measure]],
                    reporter="JP",
                    partner_name=labels[country][dims[country]],
                    partner_native=dims[country],
                    native_code=dims[product],
                    flow=flow,
                    source_id=adapter.source_id,
                    valuation="FOB" if flow == "export" else "CIF",
                    native_label=labels[product][dims[product]],
                    currency="JPY",
                    amount=scale * row["value"],
                )
            if not records or not records[-1]["next_key"]:
                break
            nxt = int(records[-1]["next_key"])
            if nxt <= position:
                raise ValueError("Repeated e-Stat page")
            position = nxt


def boj_rates(adapter, get, start, end):
    raw = get(*adapter.build_request(start_date=start.replace("-", ""), end_date=end.replace("-", "")))
    for row in adapter.parse(raw):
        period = row["period"].replace("/", "").replace("-", "").replace("M", "")
        if len(period) != 6 or not period.isdigit() or row["value"] is None:
            continue
        if (
            row["series_code"] != "FXERM07"
            or row["value"] <= 0
            or str(row["frequency"]).upper() not in ("MONTHLY", "M")
        ):
            raise ValueError("Invalid BoJ series or rate")
        yield period[:4] + "-" + period[4:], 1 / row["value"]


# Reviewed e-Stat table releases, 2026-12-25. Unknown periods remain unclassified.
def release_status(month):
    if month == "2026-11":
        return {"export": "detailed", "import": "provisional_9_digit",
                "published": "2026-12-25", "export_table": "0004049306", "import_table": "0004049326"}
    return None


def provisional_imports(folder):
    """Read the status captured at collection time, never infer it from today's date."""
    if not folder:
        return []
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    return sorted(f"{key[3:7]}-{key[7:]}" for key, stats in manifest.items()
                  if key.startswith("JP_") and len(key) == 9 and key[3:].isdigit()
                  and stats.get("publication", {}).get("import") == "provisional_9_digit"
                  and (folder / f"panel_JP_{key[3:7]}-{key[7:]}.parquet").is_file())
