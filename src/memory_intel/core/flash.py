"""Resolve a Flash declaration to the exact spelling in the concordance."""

import re


def flash_schedule_code(code: str, source: str | None, flow: str | None, period: str | None) -> str | None:
    """Limit matches to reviewed schedules. None of these codes separates NAND and NOR."""
    if not re.fullmatch(r"[0-9]{4}(?:-(?:0[1-9]|1[0-2]))?", str(period)):
        return None
    year = int(str(period)[:4])
    direction = str(flow).lower()
    if direction not in {"import", "export"}:
        return None
    native = re.sub(r"[. -]", "", code)
    # Annual references in docs/sources/japan-memory-schedules.md.
    if source == "trade_jp_estat" and 2007 <= year <= 2026:
        suffix = "031" if direction == "import" else "921"
        if native == "854232" + suffix:
            return "8542.32-" + suffix
    # EU CN8: the last two digits identify a capacity band.
    if source == "trade_eurostat_comext" and 2010 <= year <= 2026:
        if native in {"85423261", "85423269"}:
            return "8542 32 " + native[-2:]
    # Korea Customs UNI-PASS, 2027 HSK schedule. Prior years require review.
    if source == "trade_kr_customs" and year == 2027 and native == "8542321030":
        return "8542.32-1030"
    return None
