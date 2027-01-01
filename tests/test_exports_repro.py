"""Phase 6 tests: 14-section HTML briefing, inline ECharts, CSV/JSON exporters, and reproducibility."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from memory_intel.api.app import _apply_trade_filters, create_app
from memory_intel.api.catalog_reader import CatalogReader
from memory_intel.api.snapshot_reader import SnapshotBundle, SnapshotReader
from memory_intel.derived.indicators import DerivedIndicatorBuilder
from memory_intel.orchestration import build_demo_snapshot
from memory_intel.reporting.exporters import (
    compute_manifest_sha256,
    export_csv,
    export_json,
    export_json_bytes,
    filter_trade_rows,
    sanitize_csv_cell,
)
from memory_intel.reporting.html_briefing import render_html_briefing

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures"
FIXED_TS = "2026-12-27T12:00:00Z"


@pytest.mark.parametrize("select", [_apply_trade_filters, filter_trade_rows])
def test_flash_filters_require_matching_customs_schedule(select):
    base = dict(source_id="trade_jp_estat", flow_code="export", period_key="2025-01",
                product_code_native="854232921", harmonised_product_id="memory_ic_nand",
                product_desc_native="Flash / NAND")
    valid = [
        base,
        dict(base, flow_code="import", product_code_native="8542.32-031"),
        dict(base, source_id="trade_eurostat_comext", product_code_native="8542 32 61"),
        dict(base, source_id="trade_eurostat_comext", product_code_native="85423269"),
        dict(base, source_id="trade_kr_customs", period_key="2027", product_code_native="8542.32-1030"),
    ]
    rows = valid + [dict(base, flow_code="import"), dict(base, period_key="2006-12"),
                    dict(base, period_key="2025-13"), dict(base, source_id="trade_us_census"),
                    dict(base, product_code_native="852351"), dict(base, product_code_native="854232")]
    assert select(rows, product_group="flash") == valid
    builder = DerivedIndicatorBuilder()
    for row in rows:
        product, _, confidence = builder.map_product(
            row["product_code_native"], source=row["source_id"],
            flow=row["flow_code"], period=row["period_key"],
        )
        assert (product == "memory_ic_flash") == (row in valid)
        if row in valid:
            assert confidence == "exact"
    for name in ("nand", "nor", "memory_ic_nand", "memory_ic_nor"):
        assert select(rows, product_group=name) == []


@pytest.fixture(scope="module")
def demo_env(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("phase6_demo")
    data_dir = base / "data"
    backups_dir = base / "backups"
    job = build_demo_snapshot(
        data_dir=data_dir,
        backups_dir=backups_dir,
        fixtures_dir=FIXTURES_DIR,
    )
    assert job.status == "succeeded"
    return {"data_dir": data_dir, "backups_dir": backups_dir}


@pytest.fixture()
def active_bundle(demo_env: dict[str, Path]) -> tuple[SnapshotBundle, list[dict]]:
    reader = SnapshotReader(demo_env["data_dir"])
    bundle = reader.load_active()
    rows = reader.merged_observations(bundle)
    return bundle, rows


def test_html_briefing_contains_all_14_sections(
    active_bundle: tuple[SnapshotBundle, list[dict]],
) -> None:
    bundle, rows = active_bundle
    catalog = CatalogReader(REPO_ROOT)
    html = render_html_briefing(bundle, catalog=catalog, rows=rows, generated_ts=FIXED_TS)

    for num in range(1, 15):
        assert f'id="sec-{num:02d}"' in html, f"Missing section id sec-{num:02d}"
        assert f"{num:02d}." in html, f"Missing numbered heading {num:02d}."


def test_html_briefing_embeds_inline_echarts_with_zero_cdn_urls(
    active_bundle: tuple[SnapshotBundle, list[dict]],
) -> None:
    bundle, rows = active_bundle
    catalog = CatalogReader(REPO_ROOT)
    html = render_html_briefing(bundle, catalog=catalog, rows=rows, generated_ts=FIXED_TS)

    # Inline ECharts script must be embedded and substantial (> 500 KB)
    assert len(html) > 500_000
    assert "echarts.init" in html
    assert "briefing-chart-data" in html

    # ZERO external CDN URLs anywhere in the HTML briefing
    forbidden_cdn_patterns = [
        r"https?://cdn\.",
        r"https?://fonts\.googleapis\.com",
        r"https?://fonts\.gstatic\.com",
        r"https?://unpkg\.com",
        r"https?://cdn\.jsdelivr\.net",
        r"https?://cdnjs\.cloudflare\.com",
        r"https?://ajax\.googleapis\.com",
    ]
    for pattern in forbidden_cdn_patterns:
        assert not re.search(pattern, html, flags=re.IGNORECASE), f"Forbidden CDN URL matched: {pattern}"


def test_html_briefing_has_print_css_and_provenance_labels(
    active_bundle: tuple[SnapshotBundle, list[dict]],
) -> None:
    bundle, rows = active_bundle
    catalog = CatalogReader(REPO_ROOT)
    html = render_html_briefing(bundle, catalog=catalog, rows=rows, generated_ts=FIXED_TS)

    assert "@media print" in html
    assert "break-inside: avoid" in html

    for label in ("OBSERVED", "CALCULATED", "ESTIMATED", "INTERPRETATION"):
        assert label in html, f"Missing evidence label {label}"

    # Demo snapshot is synthetic and must carry unmistakable banner
    assert bundle.is_synthetic is True
    assert "SYNTHETIC" in html
    assert "SYNTHETIC DATA — DEMO FIXTURE" in html


def test_html_briefing_reproducibility_sha256_parity(
    active_bundle: tuple[SnapshotBundle, list[dict]],
) -> None:
    bundle, rows = active_bundle
    catalog = CatalogReader(REPO_ROOT)

    html_a = render_html_briefing(bundle, catalog=catalog, rows=rows, generated_ts=FIXED_TS).encode(
        "utf-8"
    )
    html_b = render_html_briefing(bundle, catalog=catalog, rows=rows, generated_ts=FIXED_TS).encode(
        "utf-8"
    )
    sha_a = hashlib.sha256(html_a).hexdigest()
    sha_b = hashlib.sha256(html_b).hexdigest()
    assert sha_a == sha_b


def test_csv_formula_injection_neutralization_preserves_numbers() -> None:
    assert sanitize_csv_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert sanitize_csv_cell("+1+1") == "'+1+1"
    assert sanitize_csv_cell("-2+3") == "'-2+3"
    assert sanitize_csv_cell("@SUM(A1:A2)") == "'@SUM(A1:A2)"
    assert sanitize_csv_cell("\t=1") == "'\t=1"
    assert sanitize_csv_cell("normal text") == "normal text"

    # Numeric values (including negative floats/ints) MUST remain untouched
    assert sanitize_csv_cell(-123.45) == -123.45
    assert sanitize_csv_cell(-100) == -100
    assert sanitize_csv_cell(0) == 0
    assert sanitize_csv_cell(42.5) == 42.5
    assert sanitize_csv_cell(True) is True
    assert sanitize_csv_cell(None) is None


def test_csv_exporter_bom_caveats_q15_and_formula_safety(
    active_bundle: tuple[SnapshotBundle, list[dict]],
) -> None:
    bundle, rows = active_bundle

    # Plain UTF-8 without BOM
    plain_bytes, plain_meta = export_csv(
        bundle, rows, bom=False, include_caveats_header=False, generated_ts=FIXED_TS
    )
    assert not plain_bytes.startswith(b"\xef\xbb\xbf")
    assert plain_meta["bom"] is False
    assert plain_meta["filters_applied"]["include_reexports"] is False

    # UTF-8-BOM with caveats header
    bom_bytes, bom_meta = export_csv(
        bundle, rows, bom=True, include_caveats_header=True, generated_ts=FIXED_TS
    )
    assert bom_bytes.startswith(b"\xef\xbb\xbf")
    decoded = bom_bytes.decode("utf-8-sig")
    assert decoded.startswith("# snapshot_id=")
    assert "# caveat_1=" in decoded
    assert "SYNTHETIC DATA" in decoded
    assert bom_meta["row_count"] == plain_meta["row_count"]

    # Deterministic parity
    bom_bytes_2, _ = export_csv(
        bundle, rows, bom=True, include_caveats_header=True, generated_ts=FIXED_TS
    )
    assert hashlib.sha256(bom_bytes).hexdigest() == hashlib.sha256(bom_bytes_2).hexdigest()

    # Q15 default excludes re-exports; synthetic malicious string neutralized while negative float stays intact
    synthetic_rows = [
        {
            "observation_id": "obs_direct_1",
            "period_key": "2024-01",
            "flow_code": "export",
            "reporter_code_native": "410",
            "reporter_name_native": "South Korea",
            "partner_code_native": "842",
            "partner_name_native": "United States",
            "product_code_native": "854232",
            "native_value": -1250.5,
            "notes_caveats": "=HYPERLINK('http://evil.example')",
            "quality_status": "observed_positive",
        },
        {
            "observation_id": "obs_reexp_1",
            "period_key": "2024-01",
            "flow_code": "re_export",
            "reporter_code_native": "344",
            "reporter_name_native": "Hong Kong",
            "partner_code_native": "156",
            "partner_name_native": "China",
            "product_code_native": "854232",
            "native_value": 5000.0,
            "notes_caveats": "re-export row",
            "quality_status": "observed_positive",
        },
    ]

    csv_excl, meta_excl = export_csv(bundle, synthetic_rows, generated_ts=FIXED_TS)
    assert meta_excl["row_count"] == 1
    parsed = list(csv.DictReader(io.StringIO(csv_excl.decode("utf-8"))))
    assert parsed[0]["observation_id"] == "obs_direct_1"
    assert parsed[0]["native_value"] == "-1250.5"
    assert parsed[0]["notes_caveats"].startswith("'=HYPERLINK")

    csv_incl, meta_incl = export_csv(
        bundle,
        synthetic_rows,
        filters={"include_reexports": True},
        generated_ts=FIXED_TS,
    )
    assert meta_incl["row_count"] == 2
    assert b"obs_reexp_1" in csv_incl


def test_json_envelope_structure_and_determinism(
    active_bundle: tuple[SnapshotBundle, list[dict]],
) -> None:
    bundle, rows = active_bundle
    env = export_json(
        bundle,
        rows,
        filters={"flow": "export", "include_reexports": False},
        generated_ts=FIXED_TS,
    )

    required_keys = {
        "snapshot_id",
        "manifest_sha256",
        "software_version",
        "schema_version",
        "methodology_version",
        "taxonomy_version",
        "geo_map_version",
        "is_synthetic",
        "data_label",
        "filters_applied",
        "row_count",
        "caveats",
        "generated_ts",
        "records",
    }
    assert required_keys.issubset(env.keys())
    assert env["manifest_sha256"] == compute_manifest_sha256(bundle.manifest)
    assert env["filters_applied"]["flow"] == "export"
    assert env["filters_applied"]["include_reexports"] is False
    assert env["row_count"] == len(env["records"])
    assert env["generated_ts"] == FIXED_TS
    assert env["is_synthetic"] is True

    bytes_a = export_json_bytes(
        bundle, rows, filters={"flow": "export"}, generated_ts=FIXED_TS
    )
    bytes_b = export_json_bytes(
        bundle, rows, filters={"flow": "export"}, generated_ts=FIXED_TS
    )
    assert hashlib.sha256(bytes_a).hexdigest() == hashlib.sha256(bytes_b).hexdigest()


def test_fastapi_export_endpoints(demo_env: dict[str, Path]) -> None:
    app = create_app(
        repo_root=REPO_ROOT,
        data_dir=demo_env["data_dir"],
        backups_dir=demo_env["backups_dir"],
    )
    client = TestClient(app)

    r_html = client.get(f"/api/briefing/html?generated_ts={FIXED_TS}")
    assert r_html.status_code == 200
    assert r_html.headers["content-type"].startswith("text/html")
    assert "attachment;" in r_html.headers["content-disposition"]
    assert "echarts.init" in r_html.text

    r_csv = client.get(
        f"/api/exports/csv?bom=true&include_caveats_header=true&generated_ts={FIXED_TS}"
    )
    assert r_csv.status_code == 200
    assert r_csv.headers["content-type"].startswith("text/csv")
    assert "attachment;" in r_csv.headers["content-disposition"]
    assert r_csv.content.startswith(b"\xef\xbb\xbf")
    assert b"# snapshot_id=" in r_csv.content

    r_json = client.get(f"/api/exports/json?generated_ts={FIXED_TS}")
    assert r_json.status_code == 200
    assert r_json.headers["content-type"].startswith("application/json")
    assert "attachment;" in r_json.headers["content-disposition"]
    payload = json.loads(r_json.content.decode("utf-8"))
    assert payload["generated_ts"] == FIXED_TS
    assert payload["is_synthetic"] is True
    assert "manifest_sha256" in payload


def test_cli_export_commands(demo_env: dict[str, Path], tmp_path: Path) -> None:
    data_dir = str(demo_env["data_dir"])
    out_html = tmp_path / "briefing.html"
    out_csv = tmp_path / "export.csv"
    out_json = tmp_path / "export.json"

    for cmd in (
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "cli.py"),
            "export-briefing",
            "--data-dir",
            data_dir,
            "--generated-ts",
            FIXED_TS,
            "--output",
            str(out_html),
        ],
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "cli.py"),
            "export-csv",
            "--data-dir",
            data_dir,
            "--bom",
            "--include-caveats-header",
            "--generated-ts",
            FIXED_TS,
            "--output",
            str(out_csv),
        ],
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "cli.py"),
            "export-json",
            "--data-dir",
            data_dir,
            "--generated-ts",
            FIXED_TS,
            "--output",
            str(out_json),
        ],
    ):
        proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"CLI failed: {proc.stderr}\n{proc.stdout}"
        result = json.loads(proc.stdout)
        assert result["status"] == "ok"

    assert out_html.is_file() and out_html.stat().st_size > 500_000
    assert out_csv.read_bytes().startswith(b"\xef\xbb\xbf")
    assert json.loads(out_json.read_text(encoding="utf-8"))["generated_ts"] == FIXED_TS


def test_briefing_corridors_separate_export_and_import_flows(
    active_bundle: tuple[SnapshotBundle, list[dict]],
) -> None:
    """Phase 6 Reviewer M1: export and import between the same pair must not be conflated."""
    from memory_intel.reporting.html_briefing import _build_context

    bundle, _ = active_bundle
    catalog = CatalogReader(REPO_ROOT)
    pair_rows = [
        {
            "observation_id": "obs_exp_1",
            "source_id": "synthetic_demo",
            "period_key": "2025-01",
            "frequency": "M",
            "reporter_entity_id": "KOR",
            "reporter_name_native": "Republic of Korea",
            "partner_entity_id": "USA",
            "partner_name_native": "United States",
            "flow_code": "export",
            "product_code_native": "854232",
            "observation_status": "observed_positive",
            "quality_status": "observed_positive",
            "canonical_usd_value": 100.0,
            "derived_usd_value": 100.0,
            "source_usd_value": 100.0,
            "re_export_indicator": False,
        },
        {
            "observation_id": "obs_imp_1",
            "source_id": "synthetic_demo",
            "period_key": "2025-01",
            "frequency": "M",
            "reporter_entity_id": "KOR",
            "reporter_name_native": "Republic of Korea",
            "partner_entity_id": "USA",
            "partner_name_native": "United States",
            "flow_code": "import",
            "product_code_native": "854232",
            "observation_status": "observed_positive",
            "quality_status": "observed_positive",
            "canonical_usd_value": 40.0,
            "derived_usd_value": 40.0,
            "source_usd_value": 40.0,
            "re_export_indicator": False,
        },
    ]

    ctx = _build_context(bundle, pair_rows, catalog, generated_ts=FIXED_TS)
    corridors = ctx["top_corridors"]
    assert len(corridors) == 2
    by_flow = {c["flow"]: c["value_usd"] for c in corridors}
    assert by_flow == {"export": 100.0, "import": 40.0}


def test_real_partial_html_briefing_and_exports_stamp_caveats() -> None:
    """REAL_PARTIAL briefings and CSV/JSON exports render partial-coverage notices and caveats."""
    bundle = SnapshotBundle(
        snapshot_id="snap_real_partial_test",
        manifest={
            "snapshot_id": "snap_real_partial_test",
            "data_label": "REAL_PARTIAL",
            "is_synthetic": False,
            "created_ts": "2026-12-28T09:31:37Z",
            "source_vintages": {
                "fx_ecb": "v20261228_093112",
                "trade_eurostat_comext": "v20261228_093112",
            },
            "coverage_summary": {
                "scope_note": "Partial keyless Wave 1 coverage (EU + SG + ECB non-TWD FX).",
                "sources_succeeded": ["fx_ecb", "trade_eurostat_comext"],
                "sources_failed": ["trade_sg_singstat"],
            },
            "stale_sources": [],
            "warnings": ["trade_sg_singstat failed (HTTP 502); no synthetic substitution."],
        },
        data_label="REAL_PARTIAL",
        is_synthetic=False,
        created_ts="2026-12-28T09:31:37Z",
        observations=[],
        derived=[],
        mirror_comparisons=[],
        validation_issues=[],
        quarantine_queue=[],
        fx_rates=[],
        qualitative_items=[],
    )

    html = render_html_briefing(bundle, catalog=CatalogReader(REPO_ROOT), rows=[], generated_ts=FIXED_TS)
    assert "real-partial-ribbon" in html
    assert "badge-real-partial" in html
    assert "LIVE PARTIAL COVERAGE NOTICE (REAL_PARTIAL)" in html
    assert "trade_eurostat_comext=v20261228_093112" in html
    assert "trade_sg_singstat" in html
    assert "synthetic-ribbon" not in html.split("</style>", 1)[1]

    csv_bytes, csv_meta = export_csv(bundle, [], include_caveats_header=True, generated_ts=FIXED_TS)
    csv_text = csv_bytes.decode("utf-8")
    assert any("REAL_PARTIAL —" in c for c in csv_meta["caveats"])
    assert any("trade_sg_singstat" in c for c in csv_meta["caveats"])
    assert "REAL_PARTIAL —" in csv_text

    json_env = export_json(bundle, [], generated_ts=FIXED_TS)
    assert json_env["data_label"] == "REAL_PARTIAL"
    assert json_env["is_synthetic"] is False
    assert any("REAL_PARTIAL —" in c for c in json_env["caveats"])
    assert any("HTTP 502" in c for c in json_env["caveats"])


