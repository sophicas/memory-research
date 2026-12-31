"""Census monthly HS10 declarations. Preserve Schedule B and HTS labels."""

import os
import re


def census_month(adapter, get, month, hs6):
    for flow, code, value, basis in [
        ("exports", "E_COMMODITY", "ALL_VAL_MO", "FAS"),
        ("imports", "I_COMMODITY", "GEN_VAL_MO", "CUSTOMS"),
    ]:
        fields = (code, code + "_LDESC", "CTY_CODE", "CTY_NAME", value)
        if flow == "imports":
            fields += ("GEN_CIF_MO",)
        url, params, headers = adapter.build_request(
            flow=flow, time_period=month, hs_code=hs6 + "*", get_fields=fields
        )
        params["COMM_LVL"] = "HS10"
        raw = get(url, params, headers)
        if not raw:
            continue
        for row in adapter.parse(raw):
            native = row[code]
            if not re.fullmatch(hs6 + r"[0-9]{4}", native) or row.get("time", month) != month:
                raise ValueError("Unexpected Census product or period")
            if row[value] in (None, ""):
                continue
            yield dict(
                month=month,
                reporter="US",
                partner_name=row["CTY_NAME"],
                partner_native=row["CTY_CODE"],
                native_code=native,
                flow=flow[:-1],
                source_id=adapter.source_id,
                valuation=basis,
                currency="USD",
                amount=float(row[value]),
                native_label=row[fields[1]],
                cif_usd=float(row["GEN_CIF_MO"]) if row.get("GEN_CIF_MO") else None,
            )


def check_dataweb(rows, lookup):
    """Optional injected DataWeb client. Compare identical periods, partners and valuation."""
    token = os.getenv("USITC_DATAWEB_API_KEY")
    if not token:
        return {"status": "unavailable"}
    mismatches, checked = [], 0
    for row in rows:
        key = tuple(row[k] for k in ("month", "partner", "hs6", "flow", "valuation"))
        value = lookup(key, token)
        if value is not None:
            checked += 1
            if abs(row["usd"] - value) > abs(value) * 0.01:
                mismatches.append(key)
    return {"status": "checked" if checked else "unavailable", "checked": checked, "gaps": mismatches}
