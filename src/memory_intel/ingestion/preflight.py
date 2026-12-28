"""Offline request checks for candidate sources. Never fetch or persist data."""

import os
import re

from memory_intel.ingestion.errors import IngestionError
from memory_intel.ingestion.registry import build_default_registry


def candidate_requests(month: str, product: str, japan_table: str | None = None) -> dict:
    """Build bounded adapter kwargs. e-Stat requires table-specific dimensions."""
    if not re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", month):
        raise ValueError("Expected YYYY-MM")
    if not re.fullmatch(r"[0-9]{6}", product):
        raise ValueError("Expected a six-digit product")
    period = month.replace("-", "")
    return {
        "trade_us_census": [
            {"flow": flow, "hs_code": product, "time_period": month}
            for flow in ("imports", "exports")
        ],
        "trade_kr_customs": [
            {"strt_yymm": period, "end_yymm": period, "hs_sgmt": product}
        ],
        "trade_jp_estat": [
            {"stats_data_id": japan_table, "start_position": 1, "limit": 100000}
        ] if japan_table and japan_table.strip() else [],
        "trade_un_comtrade": [
            {"period": period, "cmd_code": product, "use_preview": True}
        ],
        "trade_hk_csd": [
            {"period_start": period, "period_end": period, "code": product, "trade_type": t}
            for t in (1, 2, 3)
        ],
    }


def check_candidates(month: str, product: str, japan_table: str | None = None) -> dict:
    """Exercise request builders with inert credentials. Do not return request data."""
    keys = {
        "trade_us_census": "US_CENSUS_API_KEY",
        "trade_kr_customs": "DATA_GO_KR_SERVICE_KEY",
        "trade_jp_estat": "JAPAN_ESTAT_APP_ID",
    }
    registry = build_default_registry()
    results = {}
    for sid, plans in candidate_requests(month, product, japan_table).items():
        key = keys.get(sid)
        adapter = registry.create_adapter(sid, env={key: "offline-only"} if key else {})
        for params in plans:
            adapter.build_request(**params)
        try:
            adapter.enforce_live_guards()
            permitted = True
        except IngestionError:
            permitted = False
        results[sid] = {
            "requests_checked": len(plans),
            "rights": adapter.config.rights_decision_status,
            "access_guard_passed": permitted,
            "required_env": key,
            "env_present": bool(os.environ.get(key, "").strip()) if key else None,
            "canonical_mapper": sid in {"trade_kr_customs", "trade_hk_csd"},
        }
    return {"offline": True, "month": month, "hs6": product, "checks": results}
