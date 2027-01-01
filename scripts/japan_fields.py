"""Read-only check of Japanese memory exports by partner, including missing cells."""
import hashlib
import json
import re
import unicodedata

from memory_intel.ingestion.japan_trade import monthly_plan, trade_tables

# Japan Customs, January 2019 export nomenclature, chapter 85.
# https://www.customs.go.jp/yusyutu/2019/data/j_85.htm
CODES_2019 = {"854232" + suffix for suffix in ("100", "911", "919", "921", "929", "990")}


def native_fields(meta, adapter, get, year, *, flow, all_partners=True):
    if flow not in {"import", "export"}:
        raise ValueError("Unexpected flow")
    table = trade_tables(year)[flow == "import"]
    periods = [f"{year}-{i:02}" for i in range(1, 13)]
    plans = [monthly_plan(meta, table, m, "854232")["dimensions"] for m in periods]
    axes = meta["GET_META_INFO"]["METADATA_INF"]["CLASS_INF"]["CLASS_OBJ"]
    labels = {}
    for axis in axes:
        items = axis["CLASS"]
        labels[axis["@id"]] = {
            str(r["@code"]): unicodedata.normalize("NFKC", r["@name"]).strip()
            for r in (items if isinstance(items, list) else [items])
        }
    (country,) = labels.keys() - plans[0].keys()
    if not all_partners:
        (france,) = [key for key, label in labels[country].items() if re.fullmatch(r"210[_ ]*フランス", label)]
    (product,) = [key for key, codes in plans[0].items() if codes.startswith("854232")]
    (measure,) = plans[0].keys() - {"time", product}
    codes = plans[0][product].split(",")
    if flow == "export" and year == 2019 and set(codes) != CODES_2019:
        raise ValueError("Unexpected 2019 Japanese export nomenclature")
    periods_by_id = {plan[measure]: m for plan, m in zip(plans, periods)}
    if len(periods_by_id) != 12:
        raise ValueError("Ambiguous monthly measures")
    annual = [k for k, v in labels[measure].items()
              if re.fullmatch(r"(?:年計|年間|合計|年|累計)?[_ ]*金額", v)]
    if len(annual) == 1:
        periods_by_id[annual[0]] = "annual"
    # Deliberately omit the measure filter to check the production monthly query.
    filters = {product: plans[0][product], "time": plans[0]["time"]}
    if not all_partners:
        filters[country] = france
    raw = get(*adapter.build_request(stats_data_id=table, dimensions=filters, start_position=1))
    records = adapter.parse(raw)
    values = json.loads(raw)["GET_STATS_DATA"]["STATISTICAL_DATA"]["DATA_INF"]["VALUE"]
    if isinstance(values, dict):
        values = [values]
    if not records or len(values) != len(records) or records[-1]["next_key"]:
        raise ValueError("Incomplete e-Stat response")
    by_partner = {}
    for entry, row in zip(values, records):
        dims = row["dimensions"]
        code = dims[product]
        if (row["stats_data_id"] != table or dims[country] not in labels[country]
                or (not all_partners and dims[country] != france) or code not in codes
                or dims["time"] != filters["time"] or dims[measure] not in labels[measure]):
            raise ValueError("Unexpected e-Stat dimensions")
        period = periods_by_id.get(dims[measure])
        if not period:
            continue
        cells = by_partner.setdefault(dims[country], {})
        key = period, code
        if key in cells:
            raise ValueError("Duplicate e-Stat value")
        text = str(entry.get("$", "")).strip()
        amount = None
        if row["value"] is not None:
            scale = {"千円": 1000, "円": 1, "Thousand yen": 1000}.get(row["unit"])
            if not scale or not re.fullmatch(r"[0-9]+(?:,[0-9]{3})*(?:\.0+)?", text):
                raise ValueError("Unexpected Japanese value field")
            amount = int(row["value"]) * scale
        cells[key] = dict(state="marker" if amount is None else "zero" if amount == 0 else "positive",
                          yen=amount, text=text, unit=row["unit"], measure=dims[measure],
                          annotations={k: v for k, v in entry.items() if k.startswith("@annotation")})
    result = dict(table=table, measures=labels[measure], sha256=hashlib.sha256(raw).hexdigest())
    return result, labels[country], by_partner, periods, codes


def inspect_fields(meta, adapter, get, year, archived, *, all_partners=False):
    result, names, by_partner, periods, codes = native_fields(
        meta, adapter, get, year, flow="export", all_partners=all_partners)
    if not all_partners:
        france, = [k for k, v in names.items() if re.fullmatch(r"210[_ ]*フランス", v)]
        return dict(**result, partner=france,
                    **summarize(by_partner.get(france, {}), periods, codes, archived))

    from memory_intel.orchestration.national import resolve_partner

    partners = {}
    excluded = {}
    for native, cells in by_partner.items():
        name = names[native]
        iso = resolve_partner(dict(reporter="JP", source_id="trade_jp_estat",
                                   partner_native=native, partner_name=name))
        if not iso or iso == "JP":
            excluded[native] = name
            continue
        if iso in partners:
            raise ValueError("Ambiguous Japanese partner mapping")
        partners[iso] = dict(native=native, label=name,
                             **summarize(cells, periods, codes, archived.get(iso, {})))
    return dict(**result, partners=partners, excluded=excluded,
                archive_only=sorted(set(archived) - set(partners)))


def summarize(cells, periods, codes, archived):
    months = []
    for period in periods:
        fields = {code: cells.get((period, code), {"state": "absent"}) for code in codes}
        amounts = [v["yen"] for v in fields.values() if v.get("yen") is not None]
        total = sum(amounts) if amounts else None
        panel = archived.get(period)
        months.append(dict(month=period, fields=fields, observed_yen=total, archived_yen=panel,
                           agrees=total == panel, numeric_cells=len(amounts)))
    checks = {}
    for code in codes:
        reported = cells.get(("annual", code), {}).get("yen")
        amounts = [cells.get((period, code), {}).get("yen") for period in periods]
        complete = reported is not None and None not in amounts
        checks[code] = dict(annual_yen=reported, agrees=sum(amounts) == reported if complete else None)
    return dict(months=months, annual=checks)
