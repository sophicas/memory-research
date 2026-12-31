"""Japan MOF monthly value by national commodity and partner."""

import json
from functools import lru_cache

from memory_intel.ingestion.japan_trade import monthly_plan, trade_tables


@lru_cache(maxsize=6)
def metadata(path):
    return json.loads(path.read_text(encoding="utf8"))


def japan_month(root, adapter, get, month, hs6):
    products = (hs6,) if isinstance(hs6, str) else tuple(hs6)
    for flow, table in zip(("export", "import"), trade_tables(int(month[:4]))):
        meta = metadata(root / "estat_metadata" / (table + ".json"))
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
                    month=month,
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
