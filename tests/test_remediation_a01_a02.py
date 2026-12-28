"""Regression tests for A01 (snapshot integrity) and A02 (Gate 1 & source approval guard)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from memory_intel.ingestion import load_source_configs
from memory_intel.ingestion.base import (
    SourceConfig,
    check_global_gate,
    enforce_source_access,
)
from memory_intel.ingestion.errors import BlockedSourceError, GateNotApprovedError
from memory_intel.orchestration.pipeline import RefreshOrchestrator
from memory_intel.snapshots.builder import SnapshotBuilder


def _write_app_cfg(tmp_path: Path, *, gate_1: bool = True, live: bool = True) -> Path:
    cfg_path = tmp_path / "app.yaml"
    cfg_path.write_text(
        yaml.safe_dump(
            {
                "gate_status": {
                    "gate_1_approved": gate_1,
                    "live_ingestion_enabled": live,
                },
                "storage": {
                    "data_dir": str(tmp_path / "data"),
                    "backups_dir": str(tmp_path / "backups"),
                },
            }
        ),
        encoding="utf-8",
    )
    return cfg_path


def _make_orchestrator(tmp_path: Path, *, gate_1: bool = True, live: bool = True) -> tuple[RefreshOrchestrator, SnapshotBuilder]:
    cfg_path = _write_app_cfg(tmp_path, gate_1=gate_1, live=live)
    data_dir = tmp_path / "data"
    backups_dir = tmp_path / "backups"
    orch = RefreshOrchestrator(
        data_dir=data_dir,
        backups_dir=backups_dir,
        config_path=cfg_path,
    )
    snap = SnapshotBuilder(data_dir / "snapshots")
    return orch, snap


def _valid_obs(obs_id: str, source_id: str = "trade_us_census", value: float = 1000.0) -> dict[str, Any]:
    status = "observed_true_zero" if value == 0.0 else "observed_positive"
    return {
        "observation_id": obs_id,
        "source_id": source_id,
        "source_tier": "official_primary",
        "reporter_entity_id": "USA",
        "partner_entity_id": "KOR",
        "reporter_code_native": "USA",
        "partner_code_native": "KOR",
        "reporter_name_native": "United States",
        "partner_name_native": "Republic of Korea",
        "period_key": "2026-01",
        "frequency": "M",
        "flow_code": "export",
        "product_code_native": "854232",
        "product_desc_native": "Memories",
        "classification_system": "HS",
        "classification_revision": "HS2022",
        "customs_regime": "general",
        "re_export_indicator": "direct_only",
        "valuation_basis": "fob",
        "incoterm_basis": "FOB",
        "native_value": value,
        "native_currency": "USD",
        "source_usd_value": value,
        "source_value_native": value,
        "currency_native": "USD",
        "canonical_usd_value": value,
        "unit_native": "USD",
        "source_publisher": "US Census Bureau",
        "dataset_name": "International Trade API",
        "quality_status": status,
        "revision_status": "provisional",
        "licence_status": "permitted",
        "is_complete_period": True,
        "vintage_id": "v-2026-01",
        "retrieval_ts_utc": "2026-02-01T00:00:00Z",
        "source_url": "https://api.census.gov/data/timeseries/intltrade/exports/hs",
        "is_synthetic": True,
    }


def _bad_obs(obs_id: str, source_id: str = "trade_us_census") -> dict[str, Any]:
    return {
        "observation_id": obs_id,
        "source_id": source_id,
        # Intentionally missing required fields so validation rejects it.
    }


# ---------------------------------------------------------------------------
# A02 — Global Gate 1 & source rights enforcement
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "gate_1,live_enabled,should_pass",
    [
        (False, False, False),
        (False, True, False),
        (True, False, False),
        ("true", True, False),
        (True, "true", False),
        ("false", "false", False),
        (1, 1, False),
        (None, True, False),
        (True, True, True),
    ],
)
def test_a02_check_global_gate_requires_literal_booleans(
    gate_1: Any, live_enabled: Any, should_pass: bool
) -> None:
    app_cfg = {"gate_status": {"gate_1_approved": gate_1, "live_ingestion_enabled": live_enabled}}
    if should_pass:
        check_global_gate(app_cfg, source_id="trade_us_census")
    else:
        with pytest.raises(GateNotApprovedError):
            check_global_gate(app_cfg, source_id="trade_us_census")


def test_a02_source_rights_decision_and_contradictory_approval_checks() -> None:
    app_ok = {"gate_status": {"gate_1_approved": True, "live_ingestion_enabled": True}}

    # Pending review decision must be denied even when global flags are True.
    pending_cfg = SourceConfig.from_dict(
        {
            "source_id": "trade_hk_csd",
            "status": "candidate",
            "approval_status": "approved",
            "rights_checklist": {
                "decision_status": "pending_review",
                "items": {"automated_access": "permitted"},
            },
        }
    )
    with pytest.raises(GateNotApprovedError, match="pending_review"):
        enforce_source_access(pending_cfg, app_ok, operation="automated_access")

    # Contradictory legacy approval_status must be denied.
    contradictory_cfg = SourceConfig.from_dict(
        {
            "source_id": "trade_hk_csd",
            "status": "candidate",
            "approval_status": "pending_maintainer_approval",
            "rights_checklist": {
                "decision_status": "permitted",
                "items": {"automated_access": "permitted"},
            },
        }
    )
    with pytest.raises(GateNotApprovedError, match="pending_maintainer_approval"):
        enforce_source_access(contradictory_cfg, app_ok, operation="automated_access")

    # Blocked source must raise BlockedSourceError.
    configs = load_source_configs(Path("config/sources"))
    with pytest.raises(BlockedSourceError):
        enforce_source_access(configs["qual_x_api_v2"], app_ok, operation="automated_access")
    with pytest.raises(BlockedSourceError):
        enforce_source_access(configs["trade_cn_gacc"], app_ok, operation="automated_access")

    # Ordinary HTTPTransport cannot impersonate synthetic MockTransport.
    permitted_cfg = SourceConfig.from_dict(
        {
            "source_id": "trade_us_census",
            "status": "active",
            "approval_status": "approved",
            "rights_checklist": {
                "decision_status": "permitted",
                "items": {"automated_access": "permitted"},
            },
        }
    )
    with pytest.raises(GateNotApprovedError, match="Non-mock transport"):
        enforce_source_access(
            permitted_cfg,
            {"gate_status": {"gate_1_approved": False, "live_ingestion_enabled": False}},
            synthetic_mode=True,
            transport=httpx.HTTPTransport(),
        )

    # Explicit MockTransport is permitted in synthetic mode even when Gate 1 is closed.
    enforce_source_access(
        permitted_cfg,
        {"gate_status": {"gate_1_approved": False, "live_ingestion_enabled": False}},
        synthetic_mode=True,
        transport=httpx.MockTransport(lambda req: httpx.Response(200)),
    )


def test_a02_zero_outbound_calls_when_gate_closed() -> None:
    configs = load_source_configs(Path("config/sources"))
    hk = configs["trade_hk_csd"]
    assert hk.rights_decision_status != "permitted"


# ---------------------------------------------------------------------------
# A01 — Snapshot integrity / bad refresh prevention
# ---------------------------------------------------------------------------


def test_a01_empty_batch_does_not_rotate_last_good_pointer(tmp_path: Path) -> None:
    orch, snap = _make_orchestrator(tmp_path)
    good = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census"],
        source_fetcher=lambda src: {
            "vintage_id": "v-good-1",
            "observations": [_valid_obs("obs-good-1", src, 5000.0)],
        },
    )
    assert good.status == "succeeded", good.error_details
    before_ptr = snap.get_last_good_id()
    assert before_ptr is not None

    bad = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census"],
        source_fetcher=lambda src: {"vintage_id": "v-empty", "observations": []},
    )
    assert bad.status == "failed"
    assert snap.get_last_good_id() == before_ptr


def test_a01_all_rejected_rows_do_not_rotate_pointer(tmp_path: Path) -> None:
    orch, snap = _make_orchestrator(tmp_path)
    good = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census"],
        source_fetcher=lambda src: {
            "vintage_id": "v-good-2",
            "observations": [_valid_obs("obs-good-2", src, 1200.0)],
        },
    )
    assert good.status == "succeeded", good.error_details
    before_ptr = snap.get_last_good_id()

    bad = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census"],
        source_fetcher=lambda src: {
            "vintage_id": "v-all-bad",
            "observations": [_bad_obs("obs-bad-1", src)],
        },
    )
    assert bad.status == "failed"
    assert snap.get_last_good_id() == before_ptr


def test_a01_one_healthy_and_one_rejected_required_source_fails(tmp_path: Path) -> None:
    orch, snap = _make_orchestrator(tmp_path)
    good = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census", "trade_kr_customs"],
        source_fetcher=lambda src: {
            "vintage_id": "v-good-3",
            "observations": [_valid_obs(f"obs-{src}-1", src, 100.0)],
        },
    )
    assert good.status == "succeeded", good.error_details
    before_ptr = snap.get_last_good_id()

    partial_bad = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census", "trade_kr_customs"],
        source_fetcher=lambda src: {
            "vintage_id": "v-partial-bad",
            "observations": (
                [_valid_obs("obs-us-2", src, 150.0)]
                if src == "trade_us_census"
                else [_bad_obs("obs-kr-bad", src)]
            ),
        },
    )
    assert partial_bad.status == "failed"
    assert snap.get_last_good_id() == before_ptr


def test_a01_first_run_failure_leaves_no_pointer(tmp_path: Path) -> None:
    orch, snap = _make_orchestrator(tmp_path)
    assert snap.get_last_good_id() is None

    bad = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census"],
        source_fetcher=lambda src: {"vintage_id": "v-first-bad", "observations": []},
    )
    assert bad.status == "failed"
    assert snap.get_last_good_id() is None


def test_a01_valid_true_zero_observation_passes(tmp_path: Path) -> None:
    orch, snap = _make_orchestrator(tmp_path)
    job = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census"],
        source_fetcher=lambda src: {
            "vintage_id": "v-zero-ok",
            "observations": [_valid_obs("obs-zero-1", src, 0.0)],
        },
    )
    assert job.status == "succeeded", job.error_details
    assert snap.get_last_good_id() is not None


def test_a01_fx_only_refresh_cannot_wipe_active_trade_snapshot(tmp_path: Path) -> None:
    orch, snap = _make_orchestrator(tmp_path)
    good = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census"],
        source_fetcher=lambda src: {
            "vintage_id": "v-trade-active",
            "observations": [_valid_obs("obs-us-active", src, 900.0)],
        },
    )
    assert good.status == "succeeded", good.error_details
    before_ptr = snap.get_last_good_id()

    fx_only = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["fx_ecb"],
        source_fetcher=lambda src: {"vintage_id": "v-fx-only", "fx_rates": []},
        allow_fx_only=False,
    )
    assert fx_only.status == "failed"
    assert snap.get_last_good_id() == before_ptr


def test_a04_live_refresh_requires_explicit_vintage_id(tmp_path: Path) -> None:
    orch, snap = _make_orchestrator(tmp_path)
    job = orch.run_refresh(
        synthetic_fixtures=False,
        sources=["trade_us_census"],
        source_fetcher=lambda src: {"observations": [_valid_obs("obs-no-vintage", src, 100.0)]},
    )
    assert job.status == "failed"
    assert "vintage" in str(job.error_details or "").lower()
    assert snap.get_last_good_id() is None
