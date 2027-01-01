"""Validate Phase 1 YAML/CSV configurations, governance logs, and draft glossary."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import yaml

from schema_utils import build_validator

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_yaml(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_all_quantitative_source_yamls_validate_and_cover_all_modules() -> None:
    validator = build_validator("source_catalog.schema.json")
    src_files = sorted((REPO_ROOT / "config" / "sources").glob("*.yaml"))
    assert len(src_files) >= 18, "Expected source YAMLs across trade, fx, filings, prices, macro, policy"

    modules_seen: set[str] = set()
    for path in src_files:
        assert "moneyrecipe" not in path.name.lower(), "Moneyrecipe must NOT be in config/sources/"
        data = _load_yaml(path)
        validator.validate(data)
        assert data["source_id"] != "moneyrecipe"
        assert data["rights_checklist"]["approval_date"] is None
        modules_seen.add(data["module"])

    assert modules_seen == {"trade", "fx", "filings", "prices", "macro", "policy"}


def test_all_qualitative_source_yamls_validate_and_x_is_blocked_blank() -> None:
    validator = build_validator("qualitative_source.schema.json")
    qual_files = sorted((REPO_ROOT / "config" / "sources" / "qualitative").glob("*.yaml"))
    assert len(qual_files) >= 5

    found_x = False
    for path in qual_files:
        data = _load_yaml(path)
        validator.validate(data)
        assert data["source_tier"] == "qualitative_lead"
        assert data["strict_ui_isolation"] is True
        assert data["never_mix_with_numeric_totals"] is True
        if data["access_channel"] == "x_api_v2":
            found_x = True
            assert data["status"] == "blocked"
            assert data["retirement_status"] == "blocked"
            assert data["approval_status"] == "blocked"
            assert data["handles"] == []
    assert found_x, "Expected qual_x_api_v2.yaml entry"


def test_moneyrecipe_excluded_from_sources_and_logged_as_unverified_lead() -> None:
    for path in (REPO_ROOT / "config" / "sources").rglob("*.yaml"):
        assert "moneyrecipe" not in path.name.lower()
    rejected_log = (REPO_ROOT / "docs" / "sources" / "deferred-sources.md").read_text(encoding="utf-8")
    assert "Moneyrecipe" in rejected_log
    assert "UNVERIFIED_LEAD" in rejected_log

    rights_log = (REPO_ROOT / "docs" / "sources" / "licensing.md").read_text(encoding="utf-8")
    assert "personal, non-commercial" in rights_log
    assert "PENDING GATE 1 MAINTAINER SIGN-OFF" in rights_log


def test_app_yaml_locked_thresholds_and_gate1_defaults() -> None:
    cfg = _load_yaml(REPO_ROOT / "config" / "app.yaml")
    assert cfg["server"]["host"] == "127.0.0.1"
    assert cfg["server"]["port"] == 8000
    assert cfg["gate_status"]["live_ingestion_enabled"] is True
    assert cfg["gate_status"]["gate_1_approved"] is True

    ret = cfg["retention"]
    assert ret["raw_months"] == 24
    assert ret["snapshots_keep"] == 12
    assert ret["disk_warning_cap_gb"] == 10
    assert ret["backups_keep"] == 5
    assert ret["backups_dir"] == "backups"

    thr = cfg["validation_thresholds"]
    assert thr["annual_vs_months_pct"] == 5.0
    assert thr["annual_vs_months_formula"] == "sym_pct_diff"
    assert thr["mirror_discrepancy_pct"] == 10.0
    assert thr["extreme_mom_pct"] == 50.0
    assert thr["extreme_yoy_pct"] == 100.0
    assert thr["extreme_min_value_usd"] == 1000000
    assert thr["stale_lag_grace_days"] == 15


def test_documentation_index_and_runtime_references() -> None:
    import re
    from memory_intel.api.catalog_reader import CatalogReader

    docs = REPO_ROOT / "docs"
    index = (docs / "README.md").read_text(encoding="utf-8")
    for page in docs.rglob("*"):
        if page.is_file() and page.suffix in {".md", ".yaml"} and page.name != "README.md":
            assert f"]({page.relative_to(docs).as_posix()})" in index
    for page in [REPO_ROOT / "README.md", *docs.rglob("*.md"),
                 REPO_ROOT / "tests/README.md", REPO_ROOT / "scripts/README.md"]:
        for target in re.findall(r"\]\((?!https?://|#)([^)]+)\)", page.read_text(encoding="utf-8")):
            assert (page.parent / target.split("#")[0]).exists(), (page, target)
    leads = CatalogReader(REPO_ROOT).load_discovery_leads()
    assert leads and all((REPO_ROOT / lead["reference_doc"]).is_file() for lead in leads)


def test_taxonomy_and_concordance_integrity() -> None:
    tax = _load_yaml(REPO_ROOT / "config" / "taxonomy" / "product_taxonomy_v1.yaml")
    assert tax["taxonomy_version"] == "1.1.0"
    assert tax["classification_baseline"]["harmonized_system_revision"] == "HS2022"
    assert tax["classification_baseline"]["core_broad_memory_ic_code"] == "854232"
    assert tax["classification_baseline"]["separate_ssd_code"] == "852351"
    assert tax["classification_baseline"]["never_combine_ssd_into_memory_ic"] is True
    assert len(tax["dimensions"]) == 7
    assert len(tax["concordance_provenance_fields"]) == 9

    csv_path = REPO_ROOT / "config" / "taxonomy" / "concordance_hs2022_national.csv"
    with csv_path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == [
            "original_code",
            "original_description",
            "harmonised_code",
            "concordance_version",
            "mapping_method",
            "mapping_confidence",
            "reviewer",
            "approval_date",
            "ambiguity",
        ]
        rows = list(reader)
    codes = {r["original_code"] for r in rows}
    # No reviewed national schedule in this release isolates NAND or NOR.
    assert not any(r["harmonised_code"] in {"memory_ic_nand", "memory_ic_nor"} for r in rows)
    assert {r["original_code"] for r in rows if r["harmonised_code"] == "memory_ic_flash"} == {
        "8542.32-1030", "8542.32-921", "8542.32-031", "8542 32 61", "8542 32 69"
    }
    assert "854232" in codes
    assert "852351" in codes
    for r in rows:
        if r["original_code"] == "UNRESOLVED":
            assert r["mapping_confidence"] == "unresolved"


def test_geography_categories_distinct_entities_and_eu_guard() -> None:
    entities = _load_yaml(REPO_ROOT / "config" / "geography" / "entities.yaml")
    assert len(entities["entity_categories"]) == 12
    ids = {e["entity_id"] for e in entities["entities"]}
    for required in ("WLD", "AREAS_NES", "CONFIDENTIAL", "EU_AGG", "HKG", "MAC", "TWN", "SGP", "CHN"):
        assert required in ids

    groups = _load_yaml(REPO_ROOT / "config" / "geography" / "groups.yaml")
    assert groups["allow_add_aggregate_to_members"] is False
    for g in groups["groups"]:
        assert g["allow_add_aggregate_to_members"] is False
        assert len(g["members"]) >= 7

    boundary = _load_yaml(REPO_ROOT / "config" / "geography" / "boundary_map.yaml")
    assert len(boundary["mappings"]) >= 1
    for m in boundary["mappings"]:
        for key in (
            "mapping_version",
            "date_validity",
            "method",
            "many_to_many_handling",
            "reviewer",
            "approval_date",
            "confidence",
        ):
            assert key in m


def test_geojson_joins_on_adm0_a3_including_taiwan_and_france() -> None:
    entities = _load_yaml(REPO_ROOT / "config" / "geography" / "entities.yaml")
    join_cfg = entities["map_join_config"]
    assert join_cfg["primary_geojson_property"] == "ADM0_A3"
    assert join_cfg["fallback_geojson_property"] == "ISO_A3_EH"
    assert "ISO_A2" in join_cfg["forbidden_join_properties"]

    geojson_path = REPO_ROOT / join_cfg["dataset_file"]
    geojson = json.loads(geojson_path.read_text(encoding="utf-8"))
    by_adm0_a3 = {
        feat["properties"]["ADM0_A3"]: feat["properties"]
        for feat in geojson["features"]
    }

    for entity in entities["entities"]:
        if entity["mappable"]:
            iso3 = entity["iso3"]
            assert iso3 in by_adm0_a3, f"Mappable entity {entity['entity_id']} missing ADM0_A3={iso3}"

    assert by_adm0_a3["TWN"]["ISO_A2"] == "CN-TW"
    assert by_adm0_a3["TWN"]["NAME"] == "Taiwan"
    assert by_adm0_a3["FRA"]["ISO_A2"] == "-99"
    assert by_adm0_a3["FRA"]["ISO_A3_EH"] == "FRA"


def test_deferred_modules_and_fx_conventions() -> None:
    deferred = _load_yaml(REPO_ROOT / "config" / "modules" / "deferred_modules.yaml")
    assert len(deferred["deferred_modules"]) >= 8
    assert len(deferred["v1_1_ux_deferrals"]) >= 4
    for entry in deferred["deferred_modules"] + deferred["v1_1_ux_deferrals"]:
        for key in ("id", "name", "target_phase", "scope", "planned_metrics", "missing_data_rationale"):
            assert key in entry

    fx = _load_yaml(REPO_ROOT / "config" / "fx" / "fx_conventions.yaml")
    assert fx["base_currency"] == "USD"
    assert fx["timing"]["allow_carry_forward"] is False
    assert fx["timing"]["missing_fx_status"] == "incompatible_currency"


def test_draft_glossary_count_uniqueness_and_domains() -> None:
    glossary = _load_yaml(REPO_ROOT / "docs" / "methodology" / "glossary-en-zh.yaml")
    assert glossary["status"] == "draft"
    assert glossary["approved_by"] is None
    terms = glossary["terms"]
    assert len(terms) >= 220

    keys = [t["key"] for t in terms]
    assert len(keys) == len(set(keys)), "Duplicate glossary term keys detected"
    domains = {t["domain"] for t in terms}
    assert {"trade", "memory_tech", "supply_chain", "financials"}.issubset(domains)
    for t in terms:
        assert t["en"].strip()
        assert t["zh_cn"].strip()
