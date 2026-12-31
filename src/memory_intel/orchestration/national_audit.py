"""Reconcile national bilateral values in native currency before promotion."""
from collections import defaultdict
import math
import re
import unicodedata


def world_totals(panel, detail, excluded):
    """Use explicit World labels only. Never add regional or unidentified aggregates."""
    def key(row):
        return (row["month"], row["reporter"], row["source_id"], row["flow"],
                row["valuation"], row.get("native_currency") or row["currency"],
                row.get("hs6") or row["native_code"][:6])

    bilateral = defaultdict(list)
    children = defaultdict(set)
    totals = defaultdict(dict)
    for row in panel:
        bilateral[key(row)].append(row["native_value"])
    for row in detail:
        children[key(row)].add(row["native_code"])
    for row in excluded:
        name = unicodedata.normalize("NFKC", str(row["partner_name"])).strip().upper()
        name = re.sub(r"^[0-9]+[ ._-]*", "", name)
        if name not in {"WORLD", "WORLD TOTAL", "TOTAL WORLD", "TOTAL FOR ALL COUNTRIES",
                        "世界", "全世界", "世界計"}:
            continue
        code = row["native_code"]
        k = key(row)
        value = row["amount"]
        if (code in totals[k] or not math.isfinite(value) or value < 0
                or not re.fullmatch(r"[0-9]{6}|[0-9]{9,10}", code)):
            raise ValueError("Ambiguous or invalid national World total")
        totals[k][code] = value

    results = []
    for k in sorted(bilateral.keys() | totals.keys()):
        month, reporter, source, flow, valuation, currency, hs6 = k
        parts = totals[k]
        observed = math.fsum(bilateral[k]) if bilateral[k] else None
        world = difference = error = None
        if not parts:
            status = "world_unavailable"
        elif hs6 not in parts and (not children[k] or not children[k].issubset(parts)):
            status = "world_detail_incomplete" if observed is not None else "bilateral_unavailable"
        else:
            world = parts[hs6] if hs6 in parts else math.fsum(parts.values())
            if observed is None:
                status = "bilateral_unavailable"
            else:
                difference = observed - world
                error = abs(difference) / world if world else None
                if world == 0:
                    status = "both_zero" if observed == 0 else "zero_world_mismatch"
                else:
                    status = "within_tolerance" if error <= 0.01 else "outside_tolerance"
        results.append(dict(month=month, reporter=reporter, source=source, flow=flow,
                            hs6=hs6, valuation=valuation, currency=currency,
                            bilateral=observed, world=world, difference=difference,
                            relative_error=error, status=status))
    return results


def validate_world(stats, panel=None):
    """A legacy checkpoint has no retained totals and remains explicitly unverifiable."""
    checks = stats.get("world_checks")
    if checks is None:
        return "legacy_unverified"
    if not checks:
        raise ValueError("Empty national World audit")
    if panel is not None:
        actual = world_totals(panel, [], [])
        def values(rows):
            return sorted((row["month"], row["reporter"], row["source"], row["flow"],
                           row["hs6"], row["valuation"], row["currency"], row["bilateral"])
                          for row in rows)
        if values(actual) != values(checks):
            raise ValueError("National World audit differs from staged declarations")
    for row in checks:
        observed, world = row["bilateral"], row["world"]
        if observed is None or not math.isfinite(observed) or observed < 0:
            raise ValueError("Missing or invalid bilateral amount")
        if world is None:
            if row["status"] in {"world_unavailable", "world_detail_incomplete"}:
                continue
        elif math.isfinite(world) and world >= 0:
            expected = "both_zero" if world == 0 else "within_tolerance"
            if row["status"] == expected and abs(observed - world) <= 0.01 * world:
                continue
        raise ValueError(f"National World reconciliation failed for {row['reporter']} "
                         f"{row['month']} {row['flow']} {row['hs6']}: {row['status']}")
    return "unverifiable" if any(row["world"] is None for row in checks) else "verified"
