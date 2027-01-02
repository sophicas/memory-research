"""Targeted tests for M2 data consistency, HS parent/child dedup, and source hygiene."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest
import yaml

from memory_intel.api.app import create_app
from memory_intel.derived.metrics import compute_trade_summary, resolve_disjoint_rows

REPO_ROOT = Path(__file__).resolve().parents[1]


def _sg_row(
    oid: str,
    product_code: str,
    usd: float,
    *,
    flow: str = "export",
    re_export_indicator: str = "direct_only",
    period: str = "2026-10",
    partner: str = "WLD",
    source_id: str = "trade_sg_singstat",
    reporter: str = "SGP",
) -> dict[str, Any]:
    return {
        "observation_id": oid,
        "source_id": source_id,
        "reporter_code_native": reporter,
        "reporter_entity_id": reporter,
        "partner_code_native": partner,
        "partner_entity_id": partner,
        "period_key": period,
        "frequency": "monthly",
        "product_code_native": product_code,
        "flow_code": flow,
        "customs_regime": "unspecified",
        "re_export_indicator": re_export_indicator,
        "classification_revision": "HS2022",
        "quality_status": "observed_positive",
        "canonical_usd_value": usd,
    }


def test_hs6_parent_and_hs8_children_are_deduplicated_without_double_counting() -> None:
    rows = [
        _sg_row("p_854232", "854232", 1483.30, flow="export", re_export_indicator="direct_only"),
        _sg_row("c_85423200", "85423200", 1483.30, flow="export", re_export_indicator="direct_only"),
        _sg_row("p_852351", "852351", 1079.75, flow="export", re_export_indicator="direct_only"),
        _sg_row("c_85235111", "85235111", 600.00, flow="export", re_export_indicator="direct_only"),
        _sg_row("c_85235199", "85235199", 479.75, flow="export", re_export_indicator="direct_only"),
        _sg_row("rp_854232", "854232", 5245.19, flow="re_export", re_export_indicator="re_export_only"),
        _sg_row("rc_85423200", "85423200", 5245.19, flow="re_export", re_export_indicator="re_export_only"),
    ]

    direct_eligible, direct_excl = resolve_disjoint_rows(rows, regime_mode="direct")
    direct_ids = {r["observation_id"] for r in direct_eligible}
    assert direct_ids == {"c_85423200", "c_85235111", "c_85235199"}
    hs_excl_direct = {
        e["observation_id"] for e in direct_excl if e["reason"] == "hs_parent_overlaps_disjoint_children"
    }
    assert hs_excl_direct == {"p_854232", "p_852351"}

    direct_summary = compute_trade_summary(rows, [], regime_mode="direct")
    assert direct_summary["export_usd"] == pytest.approx(1483.30 + 600.00 + 479.75)

    inc_eligible, inc_excl = resolve_disjoint_rows(rows, regime_mode="inclusive")
    inc_ids = {r["observation_id"] for r in inc_eligible}
    assert inc_ids == {"c_85423200", "c_85235111", "c_85235199", "rc_85423200"}
    hs_excl_inc = {
        e["observation_id"] for e in inc_excl if e["reason"] == "hs_parent_overlaps_disjoint_children"
    }
    assert hs_excl_inc == {"p_854232", "p_852351", "rp_854232"}
    # Native HS8 codes must remain intact on kept rows.
    assert {r["product_code_native"] for r in inc_eligible} == {"85423200", "85235111", "85235199"}


def test_disjoint_hs8_children_without_hs6_parent_are_all_summed() -> None:
    rows = [
        _sg_row("c1", "85235111", 100.0),
        _sg_row("c2", "85235119", 200.0),
        _sg_row("c3", "85235199", 300.0),
    ]
    eligible, exclusions = resolve_disjoint_rows(rows, regime_mode="direct")
    assert {r["observation_id"] for r in eligible} == {"c1", "c2", "c3"}
    assert exclusions == []
    summary = compute_trade_summary(rows, [], regime_mode="direct")
    assert summary["export_usd"] == pytest.approx(600.0)


def test_hs_dedup_keeps_parent_when_no_children_and_leaf_in_three_level_hierarchy() -> None:
    rows = [
        _sg_row("only_parent", "854232", 500.0, partner="USA"),
        _sg_row("lvl6", "852351", 300.0, partner="CHN"),
        _sg_row("lvl8", "85235110", 300.0, partner="CHN"),
        _sg_row("lvl10a", "8523511010", 120.0, partner="CHN"),
        _sg_row("lvl10b", "8523511090", 180.0, partner="CHN"),
    ]
    eligible, exclusions = resolve_disjoint_rows(rows, regime_mode="direct")
    assert {r["observation_id"] for r in eligible} == {"only_parent", "lvl10a", "lvl10b"}
    hs_excl = {e["observation_id"] for e in exclusions if e["reason"] == "hs_parent_overlaps_disjoint_children"}
    assert hs_excl == {"lvl6", "lvl8"}


def test_trade_cn_gacc_yaml_is_consistently_blocked() -> None:
    data = yaml.safe_load((REPO_ROOT / "config/sources/trade_cn_gacc.yaml").read_text(encoding="utf-8"))
    assert data["status"] == "blocked"
    assert data["retirement_status"] == "blocked"
    assert data["rights_checklist"]["decision_status"] == "denied"


def test_overview_product_scope_separates_core_memory_from_broad_proxy() -> None:
    snapshot = "snap_20261229_035338_be305b"
    data = REPO_ROOT / "data"
    for root in (data, data / "local-preview/production-00045-q46"):
        pointer = root / "snapshots/last_good.pointer"
        if pointer.is_file() and pointer.read_text().strip() == snapshot:
            assert (pointer.parent / snapshot).is_dir()
            break
    else:
        pytest.skip("Reference snapshot not active locally")

    app = create_app(repo_root=REPO_ROOT, data_dir=root)
    client = TestClient(app)
    resp = client.get("/api/overview")
    assert resp.status_code == 200
    payload = resp.json()

    breakdown = {item["hs6"]: item for item in payload["product_breakdown"]}
    assert "854232" in breakdown
    assert "852351" in breakdown
    assert "847330" in breakdown
    assert breakdown["854232"]["product_scope"] == "core_memory"
    assert breakdown["854232"]["is_core_memory"] is True
    assert breakdown["852351"]["product_scope"] == "adjacent_storage"
    assert breakdown["852351"]["is_core_memory"] is False
    assert breakdown["847330"]["product_scope"] == "broad_proxy"
    assert breakdown["847330"]["is_core_memory"] is False
    assert breakdown["847330"]["share_denominator"] == "selected_hs6_basket"

    scope_summary = payload["product_scope_summary"]
    assert scope_summary["mixes_broad_proxy"] is True
    assert scope_summary["mixes_adjacent_storage"] is True
    assert scope_summary["share_denominator"] == "selected_hs6_basket"
    assert scope_summary["core_memory_usd"] == pytest.approx(breakdown["854232"]["total_usd"])
    assert scope_summary["adjacent_storage_usd"] == pytest.approx(breakdown["852351"]["total_usd"])
    assert scope_summary["broad_proxy_usd"] == pytest.approx(breakdown["847330"]["total_usd"])
    assert scope_summary["core_plus_storage_usd"] == pytest.approx(
        breakdown["854232"]["total_usd"] + breakdown["852351"]["total_usd"]
    )
    assert scope_summary["selected_basket_usd"] == pytest.approx(
        sum(item["total_usd"] for item in payload["product_breakdown"]), abs=0.05
    )
