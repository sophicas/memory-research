"""Source-specific canonical mappers between adapter parse output and ObservationNormalizer (A03).

Preserves original native values, units, classifications, and provenance fields without
mutating input records. Scales reported thousands (HK$'000, Thousand SGD) exactly once
when producing native monetary fields for canonical storage, keeping exact raw strings
in ``notes_caveats`` / provenance metadata. Eurostat 100 kg units stay native here
and convert to kg only in the derived layer.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any


def _norm_period_key(raw: str, frequency: str) -> str:
    s = str(raw or "").strip()
    freq = str(frequency or "M").strip().upper()
    if freq == "A":
        return s[:4] if len(s) >= 4 else s
    if len(s) == 6 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}"
    if len(s) == 7 and s[4] in {".", "/"}:
        return f"{s[:4]}-{s[5:7]}"
    if len(s) == 8 and " " in s:
        # SingStat format: "2025 Nov"
        parts = s.split()
        if len(parts) == 2 and parts[0].isdigit():
            months = {
                "jan": "01",
                "feb": "02",
                "mar": "03",
                "apr": "04",
                "may": "05",
                "jun": "06",
                "jul": "07",
                "aug": "08",
                "sep": "09",
                "oct": "10",
                "nov": "11",
                "dec": "12",
            }
            mm = months.get(parts[1][:3].lower())
            if mm:
                return f"{parts[0]}-{mm}"
    return s


def _obs_status_from_value(value: float | None, marker: str | None = None) -> str:
    if value is None:
        tok = (marker or "").strip().lower()
        if tok in {"c", "conf", "confidential", "*"}:
            return "confidential"
        return "missing"
    if value == 0:
        return "observed_true_zero"
    if value > 0:
        return "observed_positive"
    return "pending_review"


def _scale_value(value: float | None, scale: float) -> float | None:
    if value is None:
        return None
    return float(value) * float(scale)


def map_hk_records(
    records: Iterable[Mapping[str, Any]],
    *,
    vintage_id: str,
    retrieved_at: str,
    source_url: str = "https://tradeidds.censtatd.gov.hk/api/get",
) -> list[dict[str, Any]]:
    """Map Hong Kong C&SD Trade-IDDS parsed rows into canonical observation inputs (A03)."""
    out: list[dict[str, Any]] = []
    for row in records:
        ttype = str(row.get("trade_type_native") or "").strip()
        if ttype == "1":
            flow_code, re_export_ind = "import", "unspecified"
            valuation = "CIF"
        elif ttype == "2":
            flow_code, re_export_ind = "export", "direct_only"
            valuation = "FOB"
        elif ttype == "3":
            flow_code, re_export_ind = "re_export", "re_export_only"
            valuation = "FOB"
        elif ttype == "4":
            flow_code, re_export_ind = "export", "includes_re_export"
            valuation = "FOB"
        elif ttype == "5":
            flow_code, re_export_ind = "total_trade", "aggregate_only"
            valuation = "unknown"
        else:
            flow_code, re_export_ind = "unknown", "unspecified"
            valuation = "unknown"

        freq = str(row.get("frequency") or "M").strip().upper()
        period_key = _norm_period_key(str(row.get("period_native") or ""), freq)
        raw_val = row.get("value")
        scale = float(row.get("value_scale") or 1)
        sv = str(row.get("statistic_native") or "").strip()
        is_qty = sv.upper().startswith("Q")
        unit_native = str(row.get("value_unit") or "").strip()
        marker = row.get("suppression_code")
        obs_status = _obs_status_from_value(raw_val, marker)

        scaled_money = None if is_qty else _scale_value(raw_val, scale)
        qty_val = raw_val if is_qty else None

        out.append(
            {
                "source_id": "trade_hk_csd",
                "dataset_id": "trade_idds",
                "vintage_id": vintage_id,
                "retrieval_ts_utc": retrieved_at,
                "source_url": source_url,
                "reporter_code_native": "HKG",
                "reporter_name_native": "Hong Kong SAR",
                "partner_code_native": str(row.get("partner_code_native") or "").strip(),
                "partner_name_native": str(row.get("partner_name_native") or "").strip(),
                "flow_code": flow_code,
                "re_export_indicator": re_export_ind,
                "period_key": period_key,
                "frequency": freq,
                "product_code_native": str(row.get("product_code_native") or "").strip(),
                "product_desc_native": str(row.get("statistic_desc_native") or ""),
                "classification_system": "HKHS",
                "classification_revision": "HS2022" if period_key >= "2022" else "HS2017",
                "valuation_basis": valuation.lower() if valuation in {"CIF", "FOB"} else "unknown",
                "incoterm_basis": valuation if valuation in {"CIF", "FOB"} else "unknown",
                "native_value": scaled_money,
                "native_currency": row.get("currency") if not is_qty else None,
                "quantity_1": qty_val,
                "quantity_1_unit": unit_native if is_qty else None,
                "observation_status": obs_status,
                "is_complete_period": True,
                "raw_value_native": raw_val,
                "raw_unit_native": unit_native,
                "value_scale_applied": 1.0 if is_qty else scale,
                "trade_type_native": ttype,
                "notes_caveats": (
                    f"Trade-IDDS ttype={ttype}; raw={raw_val} {unit_native}; scale={scale}"
                ),
            }
        )
    return out


def map_kr_records(
    records: Iterable[Mapping[str, Any]],
    *,
    vintage_id: str,
    retrieved_at: str,
    source_url: str = "https://apis.data.go.kr/1220000/nitemtrade/getNitemtradeList",
) -> list[dict[str, Any]]:
    """Split Korea Customs dataset 15100475 rows into separate export/import rows in EXACT USD (A03)."""
    out: list[dict[str, Any]] = []
    for row in records:
        period_key = _norm_period_key(str(row.get("period_native") or ""), "M")
        common = {
            "source_id": "trade_kr_customs",
            "dataset_id": "data_go_kr_15100475",
            "vintage_id": vintage_id,
            "retrieval_ts_utc": retrieved_at,
            "source_url": source_url,
            "reporter_code_native": "KOR",
            "reporter_name_native": "Republic of Korea",
            "partner_code_native": str(row.get("partner_code_native") or "").strip(),
            "partner_name_native": str(row.get("partner_name_native") or "").strip(),
            "period_key": period_key,
            "frequency": "M",
            "product_code_native": str(row.get("hs_code") or "").strip(),
            "product_desc_native": str(row.get("product_desc_native") or "").strip(),
            "classification_system": "HSK",
            "classification_revision": "HS2022" if period_key >= "2022" else "HS2017",
            "native_currency": "USD",
            "quantity_1_unit": "kg",
            "is_complete_period": True,
            "value_scale_applied": 1.0,  # CRITICAL: dataset 15100475 is EXACT USD, NEVER * 1000
        }
        for flow_code, val_key, wgt_key, incoterm in (
            ("export", "exp_usd", "exp_wgt_kg", "FOB"),
            ("import", "imp_usd", "imp_wgt_kg", "CIF"),
        ):
            val = row.get(val_key)
            wgt = row.get(wgt_key)
            if val is None and wgt is None:
                continue
            out.append(
                {
                    **common,
                    "flow_code": flow_code,
                    "re_export_indicator": "unspecified",
                    "valuation_basis": incoterm.lower(),
                    "incoterm_basis": incoterm,
                    "native_value": float(val) if val is not None else None,
                    "source_usd_value": float(val) if val is not None else None,
                    "quantity_1": float(wgt) if wgt is not None else None,
                    "observation_status": _obs_status_from_value(val),
                    "raw_value_native": val,
                    "raw_unit_native": "exact_usd",
                    "notes_caveats": f"Korea Customs 15100475 EXACT USD ({flow_code}); scale=1.",
                }
            )
    return out


def map_sg_records(
    records: Iterable[Mapping[str, Any]],
    *,
    vintage_id: str,
    retrieved_at: str,
    source_url: str = "https://tablebuilder.singstat.gov.sg/api/table/tabledata/T010001",
) -> list[dict[str, Any]]:
    """Map SingStat T010001/T010002 rows, scaling Thousand SGD once and separating re-exports (A03)."""
    out: list[dict[str, Any]] = []
    for row in records:
        trade_type = str(row.get("trade_type_native") or "").strip().upper()
        if "RE-EXPORT" in trade_type or "REEXPORT" in trade_type:
            flow_code, re_export_ind, incoterm = "re_export", "re_export_only", "FOB"
        elif "DOMESTIC" in trade_type:
            flow_code, re_export_ind, incoterm = "export", "direct_only", "FOB"
        elif "IMPORT" in trade_type:
            flow_code, re_export_ind, incoterm = "import", "unspecified", "CIF"
        elif "TOTAL EXPORT" in trade_type:
            flow_code, re_export_ind, incoterm = "export", "includes_re_export", "FOB"
        else:
            flow_code, re_export_ind, incoterm = "unknown", "unspecified", "unknown"

        unit = str(row.get("unit_measurement") or "").strip()
        is_thousand = "thousand" in unit.lower()
        scale = 1000.0 if is_thousand else 1.0
        raw_val = row.get("value")
        table_id = str(row.get("table_id") or "T010001").strip()
        is_qty = table_id.upper() == "T010002"
        period_key = _norm_period_key(str(row.get("period_native") or ""), "M")

        out.append(
            {
                "source_id": "trade_sg_singstat",
                "dataset_id": table_id,
                "vintage_id": vintage_id,
                "retrieval_ts_utc": retrieved_at,
                "source_url": source_url,
                "reporter_code_native": "SGP",
                "reporter_name_native": "Singapore",
                "partner_code_native": str(row.get("partner_name_native") or "").strip(),
                "partner_name_native": str(row.get("partner_name_native") or "").strip(),
                "flow_code": flow_code,
                "re_export_indicator": re_export_ind,
                "period_key": period_key,
                "frequency": "M",
                "product_code_native": str(row.get("product_code_native") or "").strip(),
                "product_desc_native": str(row.get("hs8_native") or row.get("hs6_native") or ""),
                "classification_system": "AHTN2022",
                "classification_revision": "HS2022" if period_key >= "2022" else "HS2017",
                "valuation_basis": incoterm.lower() if incoterm in {"CIF", "FOB"} else "unknown",
                "incoterm_basis": incoterm,
                "native_value": None if is_qty else _scale_value(raw_val, scale),
                "native_currency": "SGD" if not is_qty else None,
                "quantity_1": raw_val if is_qty else None,
                "quantity_1_unit": unit if is_qty else None,
                "observation_status": _obs_status_from_value(raw_val),
                "is_complete_period": True,
                "raw_value_native": raw_val,
                "raw_unit_native": unit,
                "value_scale_applied": 1.0 if is_qty else scale,
                "notes_caveats": f"SingStat {table_id}; tradeType={trade_type}; raw={raw_val} {unit}; scale={scale}",
            }
        )
    return out


def map_eurostat_records(
    records: Iterable[Mapping[str, Any]],
    *,
    vintage_id: str,
    retrieved_at: str,
    source_url: str = "https://ec.europa.eu/eurostat/api/comext/dissemination/statistics/1.0/data/DS-045409",
) -> list[dict[str, Any]]:
    """Map Eurostat Comext DS-045409 rows, keeping QUANTITY_IN_100KG native (converted only in derived) (A03)."""
    grouped: dict[tuple[str, str, str, str, str, str], dict[str, Any]] = {}
    for row in records:
        freq = str(row.get("freq") or "M").strip().upper()
        reporter = str(row.get("reporter") or "").strip()
        partner = str(row.get("partner") or "").strip()
        product = str(row.get("product") or "").strip()
        flow_raw = str(row.get("flow") or "").strip()
        period_key = _norm_period_key(str(row.get("time") or ""), freq)
        indicator = str(row.get("indicators") or "").strip().upper()
        val = row.get("value")
        key = (freq, reporter, partner, product, flow_raw, period_key)
        entry = grouped.setdefault(
            key,
            {
                "source_id": "trade_eurostat_comext",
                "dataset_id": "DS-045409",
                "vintage_id": vintage_id,
                "retrieval_ts_utc": retrieved_at,
                "source_url": source_url,
                "reporter_code_native": reporter,
                "reporter_name_native": reporter,
                "partner_code_native": partner,
                "partner_name_native": partner,
                "flow_code": "export" if flow_raw in {"2", "X", "export"} else "import" if flow_raw in {"1", "M", "import"} else "unknown",
                "re_export_indicator": "unspecified",
                "period_key": period_key,
                "frequency": freq,
                "product_code_native": product,
                "classification_system": "CN8/HS6",
                "classification_revision": "HS2022" if period_key >= "2022" else "HS2017",
                "valuation_basis": "fob" if flow_raw in {"2", "X", "export"} else "cif" if flow_raw in {"1", "M", "import"} else "unknown",
                "incoterm_basis": "FOB" if flow_raw in {"2", "X", "export"} else "CIF" if flow_raw in {"1", "M", "import"} else "unknown",
                "native_value": None,
                "native_currency": "EUR",
                "quantity_1": None,
                "quantity_1_unit": None,
                "is_complete_period": True,
                "raw_unit_native": "EUR / 100kg",
                "value_scale_applied": 1.0,
            },
        )
        if indicator == "VALUE_IN_EUROS":
            entry["native_value"] = float(val) if val is not None else None
            entry["observation_status"] = _obs_status_from_value(val, row.get("status_flag"))
        elif indicator == "QUANTITY_IN_100KG":
            # Keep 100kg strictly native; conversion to kg (* 100) belongs in the derived layer only.
            entry["quantity_1"] = float(val) if val is not None else None
            entry["quantity_1_unit"] = "100kg"
        elif indicator == "SUPPLEMENTARY_QUANTITY":
            entry["quantity_2"] = float(val) if val is not None else None
            entry["quantity_2_unit"] = "supplementary"

    results: list[dict[str, Any]] = []
    for entry in grouped.values():
        if "observation_status" not in entry:
            entry["observation_status"] = _obs_status_from_value(entry.get("native_value"))
        results.append(entry)
    return results


def map_source_records(
    source_id: str,
    records: Iterable[Mapping[str, Any]],
    *,
    vintage_id: str,
    retrieved_at: str,
    source_url: str | None = None,
) -> list[dict[str, Any]]:
    """Dispatch parsed adapter records to their canonical source mapper (A03)."""
    if source_id == "trade_hk_csd":
        return map_hk_records(records, vintage_id=vintage_id, retrieved_at=retrieved_at, **({"source_url": source_url} if source_url else {}))
    if source_id == "trade_kr_customs":
        return map_kr_records(records, vintage_id=vintage_id, retrieved_at=retrieved_at, **({"source_url": source_url} if source_url else {}))
    if source_id == "trade_sg_singstat":
        return map_sg_records(records, vintage_id=vintage_id, retrieved_at=retrieved_at, **({"source_url": source_url} if source_url else {}))
    if source_id == "trade_eurostat_comext":
        return map_eurostat_records(records, vintage_id=vintage_id, retrieved_at=retrieved_at, **({"source_url": source_url} if source_url else {}))
    return [dict(r) for r in records]
