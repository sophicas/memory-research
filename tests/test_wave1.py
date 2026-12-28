"""Offline unit & integration tests for Wave 1 keyless real-data builder (PR #16)."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import httpx
import pyarrow.parquet as pq
import pytest
import yaml

from memory_intel.api.snapshot_reader import SnapshotReader
from memory_intel.derived import DerivedIndicatorBuilder
from memory_intel.ingestion.adapters.fx import ECBFxAdapter
from memory_intel.ingestion.adapters.trade import EurostatComextAdapter, SingaporeStatAdapter
from memory_intel.ingestion.base import SourceConfig, enforce_source_access
from memory_intel.ingestion.errors import BlockedSourceError, GateNotApprovedError
from memory_intel.orchestration.wave1 import (
    WAVE1_ALLOWLIST,
    _apply_wave1_source_override,
    _load_source_config,
    build_ecb_cross_rates,
    build_wave1_snapshot,
    normalize_eurostat_records,
    normalize_singstat_records,
    parse_singstat_period,
)
from memory_intel.snapshots.builder import MANIFEST_FILENAME, SnapshotBuilder, SnapshotError

REPO_ROOT = Path(__file__).resolve().parent.parent


def _ecb_sdmx_json_envelope() -> dict:
    """Realistic ECB EXR SDMX-JSON payload including USD, SGD, and TWD (which must be excluded)."""
    return {
        "dataSets": [
            {
                "series": {
                    "0:0:0:0:0": {"observations": {"0": [1.10, 0]}},  # USD/EUR 2025-11
                    "0:1:0:0:0": {"observations": {"0": [1.43, 0]}},  # SGD/EUR 2025-11
                    "0:2:0:0:0": {"observations": {"0": [35.0, 0]}},  # TWD/EUR (must exclude)
                }
            }
        ],
        "structure": {
            "dimensions": {
                "series": [
                    {"id": "FREQ", "values": [{"id": "M"}]},
                    {"id": "CURRENCY", "values": [{"id": "USD"}, {"id": "SGD"}, {"id": "TWD"}]},
                    {"id": "CURRENCY_DENOM", "values": [{"id": "EUR"}]},
                    {"id": "EXR_TYPE", "values": [{"id": "SP00"}]},
                    {"id": "EXR_SUFFIX", "values": [{"id": "A"}]},
                ],
                "observation": [{"id": "TIME_PERIOD", "values": [{"id": "2025-11"}]}],
            }
        },
    }


def _eurostat_jsonstat_envelope(*, indicator: str, reporter: str = "EU27_2020") -> dict:
    """Realistic Eurostat Comext DS-045409 JSON-stat 2.0 payload."""
    is_qty = indicator == "QUANTITY_IN_100KG"
    # Dimensions: reporter (1) x partner (2: SGP, USA) x product (1: 854232) x flow (2: 1=import, 2=export) x time (1)
    values = (
        {"0": 25.0, "1": None, "2": 40.0, "3": 10.0}
        if is_qty
        else {"0": 100000.0, "1": None, "2": 250000.0, "3": 50000.0}
    )
    return {
        "version": "2.0",
        "class": "dataset",
        "id": ["reporter", "partner", "product", "flow", "time"],
        "size": [1, 2, 1, 2, 1],
        "dimension": {
            "reporter": {"category": {"index": {reporter: 0}}},
            "partner": {"category": {"index": {"SGP": 0, "USA": 1}}},
            "product": {"category": {"index": {"854232": 0}}},
            "flow": {"category": {"index": {"1": 0, "2": 1}}},
            "time": {"category": {"index": {"2025-11": 0}}},
        },
        "value": values,
        "status": {"1": ":"},
    }


def _singstat_page_1() -> dict:
    """Page 1 has only a non-matching HS code to prove pagination doesn't stop after hs filtering."""
    return {
        "Data": {
            "id": "T010001",
            "unitMeasurement": "Thousand Dollars",
            "isMore": True,
            "nextCursor": "cursor_page_2",
            "rows": [
                {
                    "hs8Products": "01012100 - HORSES",
                    "hs6Products": "010121 - HORSES",
                    "market": "WORLD",
                    "tradeType": "IMPORTS",
                    "period": "2025 Nov",
                    "value": "5",
                }
            ],
        },
        "DataCount": 1,
        "StatusCode": 200,
    }


def _singstat_page_2() -> dict:
    """Page 2 includes DOMESTIC EXPORTS, RE-EXPORTS, IMPORTS, TOTAL EXPORTS, and an 'na' row."""
    return {
        "Data": {
            "id": "T010001",
            "unitMeasurement": "Thousand Dollars",
            "isMore": False,
            "nextCursor": None,
            "rows": [
                {
                    "hs8Products": "85423210 - DRAM",
                    "hs6Products": "854232 - MEMORIES",
                    "market": "CHINA",
                    "tradeType": "DOMESTIC EXPORTS",
                    "period": "2025 Nov",
                    "value": "143",
                },
                {
                    "hs8Products": "85423210 - DRAM",
                    "hs6Products": "854232 - MEMORIES",
                    "market": "CHINA",
                    "tradeType": "RE-EXPORTS",
                    "period": "2025 Nov",
                    "value": "286",
                },
                {
                    "hs8Products": "85423210 - DRAM",
                    "hs6Products": "854232 - MEMORIES",
                    "market": "CHINA",
                    "tradeType": "TOTAL EXPORTS",
                    "period": "2025 Nov",
                    "value": "429",
                },
                {
                    "hs8Products": "85235110 - SSD",
                    "hs6Products": "852351 - SOLID STATE",
                    "market": "GERMANY",
                    "tradeType": "IMPORTS",
                    "period": "2025 Nov",
                    "value": "na",
                },
            ],
        },
        "DataCount": 4,
        "StatusCode": 200,
    }


def test_wave1_allowlist_and_gate_refusal(tmp_path: Path) -> None:
    assert WAVE1_ALLOWLIST == ("fx_ecb", "trade_eurostat_comext", "trade_sg_singstat")
    with pytest.raises(GateNotApprovedError):
        build_wave1_snapshot(
            allow_wave1_keyless=False,
            data_dir=tmp_path / "data",
            backups_dir=tmp_path / "backups",
        )


def test_build_ecb_cross_rates_excludes_twd_and_no_carry_forward() -> None:
    records = [
        {"freq": "M", "currency": "USD", "base_currency": "EUR", "period": "2025-10", "rate": 1.08},
        {"freq": "M", "currency": "SGD", "base_currency": "EUR", "period": "2025-10", "rate": 1.40},
        {"freq": "M", "currency": "TWD", "base_currency": "EUR", "period": "2025-10", "rate": 34.5},
        # 2025-11 has SGD only (no USD/EUR) — must NOT carry forward 2025-10 USD/EUR!
        {"freq": "M", "currency": "SGD", "base_currency": "EUR", "period": "2025-11", "rate": 1.43},
        # 2025-12 has invalid non-positive rate — must be omitted.
        {"freq": "M", "currency": "USD", "base_currency": "EUR", "period": "2025-12", "rate": 0.0},
    ]
    rows = build_ecb_cross_rates(records, vintage_id="v_test")
    assert all(r["currency"] != "TWD" for r in rows)
    assert all(r["period_key"] == "2025-10" for r in rows)
    by_ccy = {r["currency"]: r["usd_per_native"] for r in rows}
    assert by_ccy["EUR"] == pytest.approx(1.08)
    assert by_ccy["SGD"] == pytest.approx(1.08 / 1.40)


def test_normalize_eurostat_units_flows_missing_and_eu_separation() -> None:
    cfg = SourceConfig(
        source_id="trade_eurostat_comext",
        module="trade",
        status="candidate",
        approval_status=None,
        url="",
        authority_tier=2,
        api_key_requirements="None",
        rate_limits=None,
        expected_lag_days=60,
    )
    adapter = EurostatComextAdapter(cfg)
    val_records = adapter.parse(
        json.dumps(_eurostat_jsonstat_envelope(indicator="VALUE_IN_EUROS", reporter="EU27_2020")).encode()
    )
    qty_records = adapter.parse(
        json.dumps(_eurostat_jsonstat_envelope(indicator="QUANTITY_IN_100KG", reporter="EU27_2020")).encode()
    )
    de_records = adapter.parse(
        json.dumps(_eurostat_jsonstat_envelope(indicator="VALUE_IN_EUROS", reporter="DE")).encode()
    )
    out = normalize_eurostat_records(val_records, qty_records, vintage_id="v_test")
    out_de = normalize_eurostat_records(de_records, None, vintage_id="v_test")

    assert {r["reporter_code_native"] for r in out} == {"EU27_2020"}
    assert {r["reporter_code_native"] for r in out_de} == {"DE"}

    imp_sgp = next(r for r in out if r["partner_code_native"] == "SGP" and r["flow_code"] == "import")
    assert imp_sgp["incoterm_basis"] == "CIF"
    assert imp_sgp["native_currency"] == "EUR"
    assert imp_sgp["native_value"] == pytest.approx(100000.0)
    assert imp_sgp["source_usd_value"] is None
    assert imp_sgp["quantity_1"] == pytest.approx(25.0)  # native QUANTITY_IN_100KG (A03)
    assert imp_sgp["quantity_1_unit"] == "100kg"
    assert imp_sgp["quality_status"] == "observed_positive"

    missing_imp = next(r for r in out if r["partner_code_native"] == "SGP" and r["flow_code"] == "export")
    assert missing_imp["incoterm_basis"] == "FOB"
    assert missing_imp["native_value"] is None
    assert missing_imp["quality_status"] == "missing"


def test_normalize_singstat_units_reexports_and_missing() -> None:
    assert parse_singstat_period("2025 Nov") == "2025-11"
    cfg = SourceConfig(
        source_id="trade_sg_singstat",
        module="trade",
        status="candidate",
        approval_status=None,
        url="",
        authority_tier=2,
        api_key_requirements="None",
        rate_limits=None,
        expected_lag_days=30,
    )
    adapter = SingaporeStatAdapter(cfg)
    parsed = adapter.parse(
        json.dumps(_singstat_page_2()).encode(),
        hs_prefixes=("854232", "852351"),
    )
    out = normalize_singstat_records(parsed, vintage_id="v_test")
    # TOTAL EXPORTS must be excluded so domestic + re-export are never double-counted.
    assert len(out) == 3

    dom = next(r for r in out if r["flow_code"] == "export")
    assert dom["re_export_indicator"] == "direct_only"
    assert dom["incoterm_basis"] == "FOB"
    assert dom["native_currency"] == "SGD"
    assert dom["native_value"] == pytest.approx(143000.0)
    assert dom["source_usd_value"] is None
    assert "Thousand SGD" in (dom["notes_caveats"] or "")

    reexp = next(r for r in out if r["flow_code"] == "re_export")
    assert reexp["re_export_indicator"] == "re_export_only"
    assert reexp["incoterm_basis"] == "FOB"
    assert reexp["native_value"] == pytest.approx(286000.0)

    missing_imp = next(r for r in out if r["flow_code"] == "import")
    assert missing_imp["incoterm_basis"] == "CIF"
    assert missing_imp["native_value"] is None
    assert missing_imp["quality_status"] == "missing"


def test_build_wave1_snapshot_offline_end_to_end(tmp_path: Path) -> None:
    def ecb_handler(request: httpx.Request) -> httpx.Response:
        assert "TWD" not in str(request.url)
        return httpx.Response(
            200,
            json=_ecb_sdmx_json_envelope(),
            headers={"Content-Type": "application/json"},
        )

    def eu_handler(request: httpx.Request) -> httpx.Response:
        indicator = request.url.params.get("indicators", "VALUE_IN_EUROS")
        reporter = request.url.params.get("reporter", "EU27_2020")
        return httpx.Response(
            200,
            json=_eurostat_jsonstat_envelope(indicator=indicator, reporter=reporter),
            headers={"Content-Type": "application/json"},
        )

    sg_calls: list[str | None] = []

    def sg_handler(request: httpx.Request) -> httpx.Response:
        cursor = request.url.params.get("cursor")
        sg_calls.append(cursor)
        payload = _singstat_page_2() if cursor == "cursor_page_2" else _singstat_page_1()
        return httpx.Response(200, json=payload, headers={"Content-Type": "application/json"})

    data_dir = tmp_path / "data"
    backups_dir = tmp_path / "backups"
    result = build_wave1_snapshot(
        allow_wave1_keyless=True,
        data_dir=data_dir,
        backups_dir=backups_dir,
        periods=("2025-11",),
        products=("854232",),
        eurostat_reporters=("EU27_2020",),
        singstat_max_pages=5,
        fx_currencies=("USD", "SGD", "TWD"),
        promote=True,
        transports={
            "fx_ecb": httpx.MockTransport(ecb_handler),
            "trade_eurostat_comext": httpx.MockTransport(eu_handler),
            "trade_sg_singstat": httpx.MockTransport(sg_handler),
        },
    )

    assert result.status == "succeeded"
    assert result.data_label == "REAL_PARTIAL"
    assert result.is_synthetic is False
    assert result.promoted is True
    assert result.snapshot_id is not None
    assert result.last_good_snapshot_id == result.snapshot_id
    assert result.backup_path is not None and Path(result.backup_path).is_file()
    assert sg_calls == [None, "cursor_page_2"]
    assert any("TWD excluded" in w for w in result.warnings)

    # Verify raw artifact SHA-256 sidecars exist and match payload bytes.
    assert len(result.raw_artifacts) >= 4
    for raw_file_str in result.raw_artifacts:
        raw_file = Path(raw_file_str)
        meta_file = raw_file.with_name(f"{raw_file.name}.meta.json")
        assert raw_file.is_file() and meta_file.is_file()
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        assert meta["sha256"] == hashlib.sha256(raw_file.read_bytes()).hexdigest()

    # Verify manifest schema and REAL_PARTIAL provenance.
    snap_dir = data_dir / "snapshots" / result.snapshot_id
    manifest = json.loads((snap_dir / MANIFEST_FILENAME).read_text(encoding="utf-8"))
    assert manifest["data_label"] == "REAL_PARTIAL"
    assert manifest["is_synthetic"] is False
    SnapshotBuilder(data_dir / "snapshots").validate_manifest(manifest)

    # Verify native values were NOT overwritten by USD and derived USD uses exact ECB cross-rate.
    obs_rows = pq.read_table(snap_dir / "observations_normalized.parquet").to_pylist()
    derived_rows = pq.read_table(snap_dir / "trade_observations_derived.parquet").to_pylist()
    derived_by_id = {r["observation_id"]: r for r in derived_rows}

    sg_dom = next(
        r for r in obs_rows if r["source_id"] == "trade_sg_singstat" and r["flow_code"] == "export"
    )
    assert sg_dom["native_currency"] == "SGD"
    assert sg_dom["native_value"] == pytest.approx(143000.0)
    assert sg_dom["source_usd_value"] is None
    sg_dom_der = derived_by_id[sg_dom["observation_id"]]
    # 143,000 SGD * (1.10 / 1.43) = 110,000 USD exactly
    assert sg_dom_der["derived_usd_value"] == pytest.approx(110000.0)
    assert sg_dom_der["fx_source"] == "ECB"

    eu_imp = next(
        r
        for r in obs_rows
        if r["source_id"] == "trade_eurostat_comext"
        and r["partner_code_native"] == "SGP"
        and r["flow_code"] == "import"
    )
    assert eu_imp["native_currency"] == "EUR"
    assert eu_imp["native_value"] == pytest.approx(100000.0)
    assert eu_imp["quantity_1"] == pytest.approx(25.0)
    assert eu_imp["quantity_1_unit"] == "100kg"
    eu_imp_der = derived_by_id[eu_imp["observation_id"]]
    # 100,000 EUR * 1.10 = 110,000 USD; native 25 x 100kg = 2,500 kg -> 44.0 USD/kg
    assert eu_imp_der["derived_usd_value"] == pytest.approx(110000.0)
    assert eu_imp_der["quantity_1_unit"] == "kg"
    assert eu_imp_der["unit_value_valid"] is True
    assert eu_imp_der["unit_value_suppress_reason"] is None
    assert eu_imp_der["implied_unit_value_usd"] == pytest.approx(110000.0 / 2500.0)

    # Verify SnapshotReader banner copy aligns with REAL_PARTIAL.
    bundle = SnapshotReader(data_dir).load_snapshot()
    meta = bundle.banner_meta()
    assert meta["data_label"] == "REAL_PARTIAL"
    assert "LIVE PARTIAL DATA" in meta["banner_text"]


def test_partial_failure_honesty_no_synthetic_substitution(tmp_path: Path) -> None:
    def ecb_503(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    def eu_ok(request: httpx.Request) -> httpx.Response:
        indicator = request.url.params.get("indicators", "VALUE_IN_EUROS")
        return httpx.Response(
            200,
            json=_eurostat_jsonstat_envelope(indicator=indicator),
            headers={"Content-Type": "application/json"},
        )

    def sg_ok(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_singstat_page_2(), headers={"Content-Type": "application/json"})

    result = build_wave1_snapshot(
        allow_wave1_keyless=True,
        data_dir=tmp_path / "data",
        backups_dir=tmp_path / "backups",
        periods=("2025-11",),
        products=("854232",),
        eurostat_reporters=("EU27_2020",),
        promote=False,
        transports={
            "fx_ecb": httpx.MockTransport(ecb_503),
            "trade_eurostat_comext": httpx.MockTransport(eu_ok),
            "trade_sg_singstat": httpx.MockTransport(sg_ok),
        },
    )

    assert result.status == "partial"
    assert result.source_outcomes["fx_ecb"]["status"] == "error"
    assert result.source_outcomes["fx_ecb"]["http_status"] == 503
    assert result.source_outcomes["fx_ecb"]["row_count"] == 0
    assert result.is_synthetic is False
    assert result.data_label == "REAL_PARTIAL"
    assert result.row_counts["fx_rates"] == 0
    assert result.row_counts["observations_normalized"] > 0

    snap_dir = tmp_path / "data" / "snapshots" / str(result.snapshot_id)
    derived_rows = pq.read_table(snap_dir / "trade_observations_derived.parquet").to_pylist()
    # Without FX, derived USD must remain null (never fabricated).
    assert all(r["derived_usd_value"] is None for r in derived_rows)


def test_snapshot_builder_rejects_synthetic_real_partial_mixing(tmp_path: Path) -> None:
    builder = SnapshotBuilder(tmp_path / "snapshots")
    with pytest.raises(SnapshotError, match="REAL_PARTIAL"):
        builder.build_snapshot(is_synthetic=True, data_label="REAL_PARTIAL")


def test_cli_refuses_without_allow_wave1_keyless() -> None:
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "cli.py"), "build-wave1-snapshot"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert "allow-wave1-keyless" in (proc.stderr + proc.stdout)


def test_wave1_scoped_override_passes_live_guard_and_blocks_disallowed() -> None:
    wave1_app_config = {"gate_status": {"gate_1_approved": True, "live_ingestion_enabled": True}}

    # Without allow_wave1_keyless, on-disk pending_review YAMLs MUST fail live guard.
    for sid in WAVE1_ALLOWLIST:
        raw_cfg = _load_source_config(sid, allow_wave1_keyless=False)
        assert raw_cfg.rights_decision_status == "pending_review"
        with pytest.raises(GateNotApprovedError):
            enforce_source_access(raw_cfg, wave1_app_config, transport=None)

        # With explicit opt-in, strictly in-memory override passes live guard.
        overridden = _load_source_config(sid, allow_wave1_keyless=True)
        assert overridden.rights_decision_status == "permitted"
        enforce_source_access(overridden, wave1_app_config, transport=None)

    # Blocked and non-allowlisted sources MUST remain strictly rejected.
    for yaml_rel in (
        "config/sources/qualitative/qual_x_api_v2.yaml",
        "config/sources/trade_cn_gacc.yaml",
    ):
        data = yaml.safe_load((REPO_ROOT / yaml_rel).read_text(encoding="utf-8"))
        cfg = SourceConfig.from_dict(data)
        with pytest.raises(GateNotApprovedError):
            _apply_wave1_source_override(cfg, allow_wave1_keyless=True)
        with pytest.raises(BlockedSourceError):
            enforce_source_access(cfg, wave1_app_config, transport=None)
        with pytest.raises(ValueError, match="WAVE1_ALLOWLIST"):
            _load_source_config(cfg.source_id, allow_wave1_keyless=True)

    # Even a candidate non-blocked source outside WAVE1_ALLOWLIST is rejected.
    non_allowlisted = SourceConfig.from_dict(
        {
            "source_id": "trade_us_census",
            "module": "trade",
            "status": "candidate",
            "rights_checklist": {"decision_status": "pending_review"},
        }
    )
    with pytest.raises(GateNotApprovedError):
        _apply_wave1_source_override(non_allowlisted, allow_wave1_keyless=True)


def test_eurostat_native_100kg_preserved_and_derived_kg_unit_value() -> None:
    obs = {
        "observation_id": "obs_eu_100kg_test",
        "source_id": "trade_eurostat_comext",
        "reporter_code_native": "EU27_2020",
        "reporter_name_native": "EU27_2020",
        "partner_code_native": "SGP",
        "partner_name_native": "SGP",
        "period_key": "2025-11",
        "frequency": "M",
        "flow_code": "import",
        "classification_revision": "HS2022",
        "product_code_native": "854232",
        "native_value": 100000.0,
        "native_currency": "EUR",
        "source_usd_value": None,
        "quantity_1": 25.0,
        "quantity_1_unit": "100kg",
        "quality_status": "observed_positive",
        "notes_caveats": "Native unit: VALUE_IN_EUROS",
    }
    fx_rates = [
        {
            "currency": "EUR",
            "period_key": "2025-11",
            "frequency": "M",
            "usd_per_native": 1.10,
            "fx_source": "ECB",
        }
    ]
    derived = DerivedIndicatorBuilder().build_derived_rows([obs], fx_rates)
    assert len(derived) == 1
    row = derived[0]

    # Native input dict MUST NOT be mutated.
    assert obs["quantity_1"] == 25.0
    assert obs["quantity_1_unit"] == "100kg"

    # Derived layer converts 25 x 100kg = 2,500 kg -> 110,000 / 2,500 = 44.0 USD/kg.
    assert row["quantity_1_unit"] == "kg"
    assert row["derived_usd_value"] == pytest.approx(110000.0)
    assert row["unit_value_valid"] is True
    assert row["unit_value_suppress_reason"] is None
    assert row["implied_unit_value_usd"] == pytest.approx(44.0)


def test_ecb_fx_adapter_accept_header_by_format() -> None:
    cfg = _load_source_config("fx_ecb", allow_wave1_keyless=False)
    adapter = ECBFxAdapter(cfg, app_config={})

    _, _, json_headers = adapter.build_request(fmt="jsondata")
    assert json_headers["Accept"] == "application/json"

    _, _, csv_headers = adapter.build_request(fmt="csvdata")
    assert csv_headers["Accept"] == "text/csv"

    _, _, xml_headers = adapter.build_request(fmt="genericdata")
    assert xml_headers["Accept"] == "application/xml"



def test_partner_partitions_and_balance() -> None:
    from memory_intel.derived.metrics import compute_trade_summary, resolve_disjoint_rows

    def row(code, value, flow="export", month="2025-11"):
        return dict(partner_code_native=code, flow_code=flow, period_key=month,
                    reporter_code_native="EU27_2020", product_code_native="854232",
                    quality_status="observed_positive", canonical_usd_value=value)

    parts = [row("EXT_EU27_2020", 80), row("INT_EU27_2020", 20)]
    detail = [row("KR", 80), row("DE", 20)]
    imports = [row("EXT_EU27_2020", 50, "import"), row("KR", 50, "import")]
    rows = [*parts, *detail, *imports, row("WORLD", 100)]
    for data in (rows, rows[::-1]):
        summary = compute_trade_summary(data, [])
        assert summary["gross_reported_both_sides_usd"] == 150
        assert summary["net_balance_usd"] == 50
    aggregate = dict(detail[0], source_id="trade_eurostat_comext")
    member = dict(aggregate, reporter_code_native="DE")
    assert resolve_disjoint_rows([aggregate, member])[0] == [member]
    assert resolve_disjoint_rows([aggregate])[0] == [aggregate]
    assert resolve_disjoint_rows(parts)[0] == parts
    assert len(resolve_disjoint_rows(parts + [row("DE", 10, month="2025-12")])[0]) == 3


def test_bounded_wave1_selection(tmp_path):
    from memory_intel.orchestration.wave1 import expand_months

    assert len(expand_months(["2024-01:2025-12", "2025-01"])) == 24
    for periods in [[], ["2025-13"], ["2024-01:2026-01"], ["2025-01:2024-01"]]:
        with pytest.raises(ValueError):
            expand_months(periods)
    with pytest.raises(ValueError, match="separate snapshots"):
        build_wave1_snapshot(allow_wave1_keyless=True, data_dir=tmp_path,
                             eurostat_reporters=["EU27_2020", "DE"])


def test_24_month_member_snapshot(tmp_path, monkeypatch):
    from memory_intel.orchestration.wave1 import expand_months

    monkeypatch.setattr(EurostatComextAdapter, "default_min_interval_s", 0)
    monkeypatch.setattr(SingaporeStatAdapter, "default_min_interval_s", 0)
    calls = set()
    reporters = ("DE", "NL", "IE", "FR", "IT", "AT")

    def eurostat(request):
        params = request.url.params
        rep, period, product, indicator = (params[k] for k in ("reporter", "time", "product", "indicators"))
        calls.add((rep, period, product, indicator))
        if rep == "NL" and period == "2024-02" and product == "854232":
            return httpx.Response(400, text="unavailable")
        payload = _eurostat_jsonstat_envelope(indicator=indicator, reporter=rep)
        payload["dimension"]["time"]["category"]["index"] = {period: 0}
        payload["dimension"]["product"]["category"]["index"] = {product: 0}
        return httpx.Response(200, json=payload)

    result = build_wave1_snapshot(
        allow_wave1_keyless=True, periods=("2024-01:2025-12",),
        data_dir=tmp_path / "data", backups_dir=tmp_path / "backups",
        eurostat_reporters=reporters, promote=True,
        transports={
            "fx_ecb": httpx.MockTransport(lambda _: httpx.Response(200, json=_ecb_sdmx_json_envelope())),
            "trade_eurostat_comext": httpx.MockTransport(eurostat),
            "trade_sg_singstat": httpx.MockTransport(lambda _: httpx.Response(400)),
        },
    )
    assert result.status == "partial"
    assert not result.promoted
    assert not (tmp_path / "data/snapshots/last_good.pointer").exists()
    assert len(calls) == 24 * 6 * 2 * 2 - 1
    assert result.source_outcomes["trade_eurostat_comext"]["status"] == "partial"
    folder = tmp_path / "data/snapshots" / result.snapshot_id
    coverage = json.loads((folder / MANIFEST_FILENAME).read_text())["coverage_summary"]
    assert coverage["missing_eurostat_slices"] == ["NL/854232/2024-02"]
    assert coverage["periods"] == list(expand_months(["2024-01:2025-12"]))
    assert coverage["reporter_count"] == 6
    assert len(coverage["missing_singstat_filters"]) == 24
    derived = pq.read_table(folder / "trade_observations_derived.parquet").to_pylist()
    assert {r["reporter_entity_id"] for r in derived} == {"DEU", "NLD", "IRL", "FRA", "ITA", "AUT"}
