"""Official national declarations. Keep re-exports and unresolved partners separate."""

import csv
import json
import math
import re
import unicodedata
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from memory_intel.core.constants import build_geo_lookup

from .history import ECB
from .jp_trade import boj_rates
from .wave1 import SINGSTAT_MARKETS, parse_singstat_period, period_to_singstat_time_filter


def historical_fx(registry, get, start, end, currencies):
    """USD per one native currency unit, using same-month official averages."""
    rates = {}
    if set(currencies) & {"HKD", "SGD", "EUR"}:
        eur = {}
        for code in ["USD", *sorted(set(currencies) & {"HKD", "SGD"})]:
            raw = get(
                ECB.replace(".USD.", f".{code}."),
                dict(startPeriod=start, endPeriod=end, format="csvdata"),
                {"Accept": "text/csv"},
            )
            for row in csv.DictReader(raw.decode("utf-8-sig").splitlines()):
                m = row["TIME_PERIOD"]
                if row["OBS_VALUE"] and start <= m <= end:
                    rate = float(row["OBS_VALUE"])
                    if not math.isfinite(rate) or rate <= 0 or (m, code) in eur:
                        raise ValueError("Invalid or duplicate monthly exchange rate")
                    eur[m, code] = rate
        for (m, code), value in eur.items():
            if (m, "USD") in eur:
                rates[m, "EUR"] = eur[m, "USD"]
                rates[m, code] = eur[m, "USD"] / value
    if "JPY" in currencies:
        for m, rate in boj_rates(registry.create_adapter("fx_boj"), get, start, end):
            if start <= m <= end:
                if (m, "JPY") in rates or not math.isfinite(rate) or rate <= 0:
                    raise ValueError("Invalid BoJ observation")
                rates[m, "JPY"] = rate
    return rates


def hub_month(adapter, get, month, products, *, max_pages=8, progress=None, world_only=False):
    period = month.replace("-", "")
    if adapter.source_id == "trade_hk_csd":
        for hs in products:
            for mode in ("1", "2", "3"):
                raw = get(
                    *adapter.build_request(
                        period_start=period, period_end=period, trade_type=mode, code=hs
                    )
                )
                for r in adapter.parse(raw, world_only=world_only):
                    if (
                        r["period_native"] != period
                        or str(r["trade_type_native"]) != mode
                        or str(r["product_code_native"]) != hs
                        or r["currency"] != "HKD"
                    ):
                        raise ValueError("Unexpected HK declaration")
                    if r["value"] is not None:
                        yield dict(
                            month=month,
                            source_id=adapter.source_id,
                            reporter="HK",
                            partner_native=r["partner_code_native"],
                            partner_name=r["partner_name_native"],
                            flow="import" if mode == "1" else "export",
                            reexport=mode == "3",
                            valuation="CIF" if mode == "1" else "FOB",
                            native_code=hs,
                            currency="HKD",
                            amount=r["value"] * r["value_scale"],
                        )
        return
    for hs in dict.fromkeys(products):
        for r in singstat_rows(adapter, get, month, hs, max_pages, progress):
            kind = r["trade_type_native"]
            if kind not in ("IMPORT", "IMPORTS", "MERCHANDISE IMPORTS", "DOMESTIC EXPORTS", "RE-EXPORTS") or r["value"] is None:
                continue
            if (
                parse_singstat_period(r["period_native"]) != month
                or r["currency"] != "SGD"
                or r["unit_measurement"].lower() not in ("thousand dollars", "thousand sgd")
            ):
                raise ValueError("Unexpected SingStat period or scale")
            imp = kind in ("IMPORT", "IMPORTS", "MERCHANDISE IMPORTS")
            yield dict(
                month=month,
                source_id=adapter.source_id,
                reporter="SG",
                partner_name=r["partner_name_native"],
                partner_native=r["partner_name_native"],
                flow="import" if imp else "export",
                reexport=kind == "RE-EXPORTS",
                valuation="CIF" if imp else "FOB",
                native_code=r["product_code_native"],
                currency="SGD",
                amount=r["value"] * 1000,
            )


def singstat_rows(adapter, get, month, hs, max_pages=8, progress=None):
    """Search a single HS6, then discard unrelated matches before normalization."""
    cursor, seen = None, set()
    pages = 0
    while True:
        if pages >= max_pages:
            raise ValueError(f"Incomplete SingStat month {month}: page limit {max_pages} reached")
        pages += 1
        raw = get(
            *adapter.build_request(
                resource_id="T010001", cursor=cursor, search_hs6=hs, time_filter=period_to_singstat_time_filter(month)
            )
        )
        data = json.loads(raw)["Data"]
        if progress:
            progress(f"SG {month} {hs} page {pages}/{max_pages} bytes={len(raw)}")
        rows = adapter.parse(raw)
        if not isinstance(data.get("rows"), list) or len(rows) != len(data["rows"]):
            raise ValueError("Malformed SingStat page")
        for row in rows:
            if re.fullmatch(hs + r"(?:[0-9]{2})?", row["product_code_native"]):
                yield row
        if data.get("isMore") is False:
            break
        cursor = data.get("nextCursor")
        if data.get("isMore") is not True or not isinstance(cursor, str) or not cursor.strip() or cursor in seen:
            raise ValueError("Incomplete SingStat pagination")
        seen.add(cursor)


@lru_cache
def countries():
    root = Path(__file__).resolve().parents[3]
    iso = json.loads((root / "config/geography/iso3166.json").read_text(encoding="utf8"))
    reverse = {v: k for k, v in iso.items()}
    names = {k.upper(): reverse[v] for k, v in build_geo_lookup().items() if v in reverse}
    for feature in json.loads(
        (root / "assets/geo/ne_50m_admin_0_countries.geojson").read_text(encoding="utf8")
    )["features"]:
        info = feature["properties"]
        if info.get("ISO_A2") in iso:
            for field in ("NAME_EN", "NAME_JA", "ADMIN"):
                if info.get(field):
                    names[info[field].upper()] = info["ISO_A2"]
    names.update({k: k for k in iso})
    names.update({"米国": "US", "韓国": "KR", "英国": "GB"})
    names.update(
        {
            "EL": "GR",
            "UK": "GB",
            "XS": "RS",
            "XK": "XK",
            "QA": "QA",
            "KOREA, SOUTH": "KR",
            "SOUTH KOREA": "KR",
            "大韓民国": "KR",
            "中国": "CN",
            "中華人民共和国": "CN",
            "アメリカ合衆国": "US",
            "香港": "HK",
            "台湾": "TW",
            "タイ": "TH",
            "フランス": "FR",
        }
    )
    return names


# Japan Customs chapter 85, 8542.32. Import and export schedules differ.
# Historical code hierarchy and annual sources in docs/sources/japan-memory-schedules.md.
# https://www.customs.go.jp/yusyutu/2026_01_01/data/j_85.htm
# https://www.customs.go.jp/tariff/2026_04_01/data/j_85.htm
JP_MEMORY = {
    "export": {
        "854232911": "DRAM",
        "854232921": "Flash",
        "854232100": "Unmounted memory",
        "854232919": "Other RAM",
        "854232929": "Other ROM",
        "854232990": "Other memory",
    },
    "import": {
        "854232011": "DRAM",
        "854232021": "DRAM",
        "854232031": "Flash",
        "854232019": "Other unmounted memory",
        "854232029": "Other RAM",
        "854232039": "Other ROM",
        "854232090": "Other memory",
    },
}


def _flash_family(text):
    # Only dated, flow-specific schedule mappings may name NAND or NOR.
    # A legacy subtype label or free text can at most identify the family.
    # Avoid the English conjunction in descriptions such as "neither RAM nor ROM".
    return text.strip() == "NOR" or bool(re.search(r"(?<![A-Z])NAND(?![A-Z])|ナンド", text))


_RELATED_PRODUCTS = {
    "852351": "Solid-state storage",
    "847330": "Computer parts",
    "848620": "Semiconductor equipment",
    "848690": "Equipment parts",
    "847150": "Processing units",
    "847180": "Other computer units",
}


def memory_label(source, flow, code, description, month=None):
    # A product description can mention memory without classifying the goods as ICs.
    product = _RELATED_PRODUCTS.get(str(code)[:6])
    if product:
        return product
    text = unicodedata.normalize("NFKC", str(description or "")).upper()
    if source == "trade_jp_estat":
        mapped = JP_MEMORY.get(flow, {}).get(str(code))
        if mapped and (month is None or (
            "2007-01" <= month <= "2026-12" and re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month)
        )):
            return mapped
        for term, tag in (
            ("ダイナミック", "DRAM"),
            ("スタティック", "SRAM"),
            ("フラッシュ", "FLASH"),
        ):
            text = text.replace(term, tag)
    tags = {t for t in ("DRAM", "SRAM", "FLASH") if t in text}
    if _flash_family(text):
        tags.add("FLASH")
    if len(tags) != 1:
        return "Unspecified ICs"
    return "Flash" if "FLASH" in tags else tags.pop()


def detail_label(source, flow, code, label, month=None):
    """Apply the same schedule rules to legacy labels without rewriting vintages."""
    product = _RELATED_PRODUCTS.get(str(code)[:6])
    if product:
        return product
    if source == "trade_jp_estat" or _flash_family(unicodedata.normalize("NFKC", str(label)).upper()):
        return memory_label(source, flow, code, label, month)
    return label


# Reviewed against Census Schedule C and Japan Customs country list.
# A code is scoped to its source and expected label to avoid historical reuse.
PARTNER_VERSION = 2
CENSUS_PARTNERS = {
    "2360": ("BAHAMAS", "BS"), "2483": ("ST KITTS AND NEVIS", "KN"),
    "2487": ("ST LUCIA", "LC"), "2488": ("ST VINCENT AND THE GRENADINES", "VC"),
    "2777": ("CURACAO", "CW"), "2831": ("GUADELOUPE", "GP"),
    "2839": ("MARTINIQUE", "MQ"), "3170": ("FRENCH GUIANA", "GF"),
    "4039": ("NORWAY", "NO"), "4720": ("GIBRALTAR", "GI"),
    "4803": ("KOSOVO", "XK"), "5460": ("BURMA", "MM"),
    "6820": ("MICRONESIA", "FM"), "7480": ("COTE D'IVOIRE", "CI"),
    "7630": ("CONGO", "CG"), "7810": ("BRITISH INDIAN OCEAN TERRITORIES", "IO"),
    "7881": ("MAYOTTE", "YT"), "7904": ("REUNION", "RE"),
}
JAPAN_PARTNERS = {
    # Japan Customs statistical country codes, appendix 1. 622 is a group.
    # https://www.customs.go.jp/toukei/sankou/dgorder/a1.htm
    "317": ("タークス及びカイコス諸島(英)", "TC"),
    "332": ("英領バージン諸島", "VG"),
    "335": ("セントクリストファー・ネービス", "KN"),
    "548": ("レユニオン(仏)", "RE"),
    "107": ("モンゴル", "MN"), "202": ("ノルウェー", "NO"),
    "219": ("ジブラルタル(英)", "GI"), "324": ("プエルトリコ(米)", "PR"),
    "328": ("ケイマン諸島(英)", "KY"), "537": ("セントヘレナ及びその附属諸島(英)", "SH"),
    "618": ("ニューカレドニア(仏)", "NC"), "619": ("仏領ポリネシア", "PF"),
    "620": ("グアム(米)", "GU"), "625": ("マーシャル", "MH"), "626": ("ミクロネシア", "FM"),
}


def reviewed_partner(row, name):
    code = str(row.get("partner_native", "")).strip()
    if row["reporter"] == "US" and row.get("source_id") == "trade_us_census":
        match = CENSUS_PARTNERS.get(code)
    elif row["reporter"] == "JP" and row.get("source_id") == "trade_jp_estat":
        number = code[-3:]
        if not str(row["partner_name"]).strip().startswith(number + "_"):
            return None
        match = JAPAN_PARTNERS.get(number)
    else:
        return None
    return match[1] if match and name == match[0] else None


def resolve_partner(r):
    name = re.sub(r"^[0-9]+[ ._-]*", "", str(r["partner_name"]).strip()).upper()
    if r["reporter"] == "SG" and name in SINGSTAT_MARKETS:
        return SINGSTAT_MARKETS[name][0]
    partner = countries().get(name) if name and not name.isdigit() else None
    if not partner:
        partner = reviewed_partner(r, name)
    if not partner and r["reporter"] == "HK":
        partner = countries().get(str(r["partner_native"]).upper())
    return partner


def normalize(records, rates, *, resolver=None):
    if resolver is None:
        resolver = resolve_partner
    groups = defaultdict(dict)
    excluded = []
    for r in records:
        partner = resolver(r)
        month, currency = r["month"], r["currency"]
        rate = 1.0 if currency == "USD" else rates.get((month, currency))
        if not partner or partner == r["reporter"] or rate is None:
            excluded.append(dict(r, reason="missing_fx" if rate is None else "unmapped_or_aggregate"))
            continue
        native = r["native_code"]
        if not math.isfinite(r["amount"]) or r["amount"] < 0 or not re.fullmatch(r"[0-9]{6,10}", native):
            raise ValueError("Invalid national declaration")
        key = month, r["reporter"], partner, native[:6], r["flow"], r.get("reexport", False)
        if native in groups[key]:
            raise ValueError(f"Duplicate national code {key} {native}")
        groups[key][native] = dict(r, partner=partner, usd=r["amount"] * rate)
    panel, details, reexports = [], [], []
    for (month, reporter, partner, hs, flow, rex), parts in groups.items():
        # A reported parent takes precedence over its children, including zero.
        children = [v for k, v in parts.items() if k != hs]
        base = parts.get(hs) or next(iter(parts.values()))
        total = base["usd"] if hs in parts else sum(x["usd"] for x in children)
        if sum(x["usd"] for x in children) > total + 0.01:
            raise ValueError("National detail exceeds HS6")
        row = dict(
            month=month,
            reporter=reporter,
            partner=partner,
            flow=flow,
            hs6=hs,
            source_id=base["source_id"],
            valuation=base["valuation"],
            usd=total,
            native_currency=base["currency"],
            native_value=base["amount"] if hs in parts else sum(x["amount"] for x in children),
            revision="HS2022"
            if base["source_id"] == "trade_sg_singstat" or month >= "2022"
            else "HS2017"
            if month >= "2017"
            else "HS2012"
            if month >= "2012"
            else "HS2007",
            euros=None,
            kg=None,
            qty=None,
            qty_unit=None,
            kg_estimated=False,
            re_export_flag="re_export_only"
            if rex
            else "direct_only"
            if reporter in ("HK", "SG") and flow == "export"
            else "unspecified",
        )
        (reexports if rex else panel).append(row)
        if not rex and reporter in ("JP", "US"):
            for child in children:
                label = memory_label(
                    child["source_id"], flow, child["native_code"], child["native_label"], month
                )
                details.append(dict(child, label=label))
    return panel, details, reexports, excluded


def active_national(root):
    pointer = root / "national" / "active.txt"
    if not pointer.is_file():
        return None
    version = pointer.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"v[0-9]{8}_[0-9]{6}", version):
        raise ValueError("Invalid national vintage")
    folder = pointer.parent / version
    if not (folder / "manifest.json").is_file():
        raise ValueError("Missing national manifest")
    return folder
