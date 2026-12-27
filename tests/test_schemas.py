"""Validate all 5 Draft 2020-12 JSON Schemas and negative rejection cases."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, ValidationError

from schema_utils import build_validator, load_schema

REPO_ROOT = Path(__file__).resolve().parent.parent

EXPECTED_SCHEMAS = (
    "observation.schema.json",
    "source_catalog.schema.json",
    "rights_checklist.schema.json",
    "qualitative_source.schema.json",
    "snapshot_manifest.schema.json",
)

EXPECTED_OBSERVATION_STATUSES = {
    "observed_positive",
    "observed_true_zero",
    "missing",
    "unreported",
    "confidential",
    "blocked",
    "source_error",
    "incompatible_classification",
    "incompatible_period",
    "incompatible_product",
    "incompatible_currency",
    "incompatible_unit",
    "estimated",
    "forecast",
    "stale",
    "pending_review",
    "rejected_update",
}

EXPECTED_RIGHTS_ITEMS = {
    "one_off_manual_access",
    "automated_access",
    "commercial_internal_research",
    "local_storage",
    "retention_of_raw_files",
    "retention_of_derived_observations",
    "reuse_in_internal_dashboard",
    "exported_reports",
    "internal_distribution",
    "external_distribution",
    "attribution",
    "caching",
    "backups",
    "revision_history",
    "api_use",
    "rate_limit_compliance",
}


_load_schema = load_schema


def _minimal_valid_observation() -> dict:
    return {
        "reporter_name_native": "Republic of Korea",
        "reporter_code_native": "410",
        "partner_name_native": "China",
        "partner_code_native": "156",
        "flow_code": "export",
        "period_key": "2025-11",
        "frequency": "M",
        "product_code_native": "854232",
        "product_desc_native": "Electronic integrated circuits: memories",
        "classification_system": "HS",
        "classification_revision": "HS2022",
        "customs_regime": "general",
        "native_value": 1000000.0,
        "native_currency": "USD",
        "source_usd_value": 1000000.0,
        "derived_usd_value": None,
        "fx_rate_used": None,
        "fx_source": None,
        "fx_period": None,
        "quantity_1": 1000.0,
        "quantity_1_unit": "kg",
        "quantity_2": None,
        "valuation_basis": "fob",
        "incoterm_basis": "FOB",
        "re_export_indicator": "direct_only",
        "source_publisher": "Korea Customs Service",
        "dataset_name": "Export/Import by HS Code",
        "source_url": "https://www.data.go.kr/",
        "retrieval_ts_utc": "2026-01-15T06:12:44Z",
        "publication_date": "2026-01-10",
        "vintage_id": "v20260115_061244_a1b2",
        "revision_status": "initial",
        "licence_status": "permitted",
        "quality_status": "observed_positive",
        "validation_flags": [],
        "notes_caveats": None,
    }


def _minimal_valid_manifest() -> dict:
    return {
        "snapshot_id": "snap_20260115_061500",
        "created_ts": "2026-01-15T06:15:00Z",
        "is_last_good": True,
        "software_version": "0.1.0",
        "schema_version": "1.0.0",
        "methodology_version": "0.1.0",
        "calculation_version": "0.1.0",
        "taxonomy_version": "1.0.0",
        "geo_map_version": "1.0.0",
        "source_vintages": {"trade_us_census": "v20260115_01"},
        "row_counts": {"native": 100, "derived": 100},
        "coverage_summary": {"latest_complete_monthly": "2025-11"},
        "stale_sources": [],
        "warnings": [],
        "file_sha256s": {"analytics.duckdb": "a" * 64},
    }


@pytest.mark.parametrize("schema_name", EXPECTED_SCHEMAS)
def test_schema_is_valid_draft_2020_12(schema_name: str) -> None:
    schema = _load_schema(schema_name)
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    Draft202012Validator.check_schema(schema)


def test_observation_schema_has_36_fields_and_17_statuses() -> None:
    schema = _load_schema("observation.schema.json")
    assert len(schema["required"]) == 36
    statuses = set(schema["$defs"]["observation_status"]["enum"])
    assert statuses == EXPECTED_OBSERVATION_STATUSES
    assert len(statuses) == 17
    assert schema["properties"]["fx_source"]["enum"] == ["ECB", "BIS", None]


def test_source_catalog_and_rights_checklist_counts() -> None:
    src_schema = _load_schema("source_catalog.schema.json")
    metadata_fields = {
        "source_id",
        "module",
        "authority_tier",
        "status",
        "schema_version",
        "rights_checklist",
    }
    catalogue_fields = set(src_schema["required"]) - metadata_fields
    assert len(catalogue_fields) == 27

    rights_schema = _load_schema("rights_checklist.schema.json")
    assert set(rights_schema["properties"]["items"]["required"]) == EXPECTED_RIGHTS_ITEMS
    assert len(rights_schema["properties"]["items"]["required"]) == 16


def test_observation_schema_accepts_valid_and_rejects_invalid() -> None:
    validator = build_validator("observation.schema.json")
    valid = _minimal_valid_observation()
    validator.validate(valid)

    bad_status = dict(valid, quality_status="invented_status")
    with pytest.raises(ValidationError):
        validator.validate(bad_status)

    bad_fx_source = dict(valid, fx_source="none")
    with pytest.raises(ValidationError):
        validator.validate(bad_fx_source)

    missing_field = dict(valid)
    del missing_field["vintage_id"]
    with pytest.raises(ValidationError):
        validator.validate(missing_field)


@pytest.mark.parametrize(
    "bad_dt",
    [
        "not-a-datetime",
        "2026-01-15",
        "2026-13-01T00:00:00Z",
        "2026-01-15T25:00:00Z",
        "2026-01-15T12:00:00",
    ],
)
def test_date_time_format_checker_rejects_invalid_timestamps(bad_dt: str) -> None:
    obs_validator = build_validator("observation.schema.json")
    obs = dict(_minimal_valid_observation(), retrieval_ts_utc=bad_dt)
    with pytest.raises(ValidationError):
        obs_validator.validate(obs)

    manifest_validator = build_validator("snapshot_manifest.schema.json")
    manifest = dict(_minimal_valid_manifest(), created_ts=bad_dt)
    with pytest.raises(ValidationError):
        manifest_validator.validate(manifest)


@pytest.mark.parametrize(
    "good_dt",
    [
        "2026-01-15T06:12:44Z",
        "2026-01-15T06:12:44.123Z",
        "2026-01-15T06:12:44+09:00",
    ],
)
def test_date_time_format_checker_accepts_valid_rfc3339(good_dt: str) -> None:
    obs_validator = build_validator("observation.schema.json")
    obs_validator.validate(dict(_minimal_valid_observation(), retrieval_ts_utc=good_dt))


def test_snapshot_manifest_schema_valid_and_negative() -> None:
    validator = build_validator("snapshot_manifest.schema.json")
    valid = _minimal_valid_manifest()
    validator.validate(valid)

    bad_hash = dict(valid, file_sha256s={"analytics.duckdb": "not-a-sha256"})
    with pytest.raises(ValidationError):
        validator.validate(bad_hash)

    missing_field = dict(valid)
    del missing_field["taxonomy_version"]
    with pytest.raises(ValidationError):
        validator.validate(missing_field)


def test_rights_checklist_is_deduplicated_via_external_ref() -> None:
    for schema_name in ("source_catalog.schema.json", "qualitative_source.schema.json"):
        schema = load_schema(schema_name)
        assert schema["properties"]["rights_checklist"] == {"$ref": "rights_checklist.schema.json"}
        assert "rights_checklist" not in schema.get("$defs", {})


def _base_blocked_qualitative_payload() -> dict:
    rights_items = {k: {"status": "denied", "note": "blocked"} for k in EXPECTED_RIGHTS_ITEMS}
    return {
        "source_id": "qual_x_test",
        "module": "qualitative",
        "authority_tier": 7,
        "status": "blocked",
        "schema_version": "1.0.0",
        "source_tier": "qualitative_lead",
        "access_channel": "x_api_v2",
        "tag": "UNVERIFIED_LEAD",
        "tos_allows_automation": False,
        "tos_allows_local_retention": False,
        "strict_ui_isolation": True,
        "never_mix_with_numeric_totals": True,
        "approval_status": "blocked",
        "handles": [],
        "publisher": "X Corp.",
        "dataset": "Test",
        "url": "https://developer.x.com/",
        "access_method": "API",
        "reporter_coverage": "N/A",
        "partner_coverage": "N/A",
        "product_coverage": "N/A",
        "classification": "N/A",
        "frequency": "ad_hoc",
        "historical_depth": "UNRESOLVED",
        "revision_policy": "N/A",
        "publication_lag": "N/A",
        "units": "N/A",
        "valuation": "N/A",
        "terms": "Restricted",
        "commercial_use_rights": "Denied",
        "automated_access_rights": "Denied",
        "local_retention_rights": "Denied",
        "redistribution_rights": "Denied",
        "attribution_requirements": "N/A",
        "authentication_requirements": "Bearer token",
        "api_key_requirements": "X_BEARER_TOKEN",
        "rate_limits": "N/A",
        "contact": "UNRESOLVED",
        "limitations": "Test",
        "last_review_date": "2026-12-27",
        "retirement_status": "blocked",
        "rights_checklist": {
            "schema_version": "1.0.0",
            "project_usage_classification": "personal_non_commercial_research",
            "source_terms_note": "Blocked.",
            "decision_status": "denied",
            "unresolved_questions": ["Awaiting approval"],
            "reviewer": None,
            "review_date": "2026-12-27",
            "approval_date": None,
            "items": rights_items,
        },
    }


def test_qualitative_schema_rejects_unapproved_x_handles() -> None:
    validator = build_validator("qualitative_source.schema.json")
    valid = _base_blocked_qualitative_payload()
    validator.validate(valid)

    bad = dict(valid, handles=["@should_be_rejected"])
    with pytest.raises(ValidationError):
        validator.validate(bad)


@pytest.mark.parametrize(
    "override",
    [
        {"approval_status": "approved"},
        {"approval_status": "pending_maintainer_approval"},
        {"retirement_status": "active"},
        {"tos_allows_automation": True},
        {"tos_allows_local_retention": True},
        {"handles": ["@blocked_handle"]},
    ],
)
def test_qualitative_schema_enforces_blocked_status_constraints(override: dict) -> None:
    validator = build_validator("qualitative_source.schema.json")
    payload = dict(_base_blocked_qualitative_payload(), access_channel="rss", **override)
    with pytest.raises(ValidationError):
        validator.validate(payload)

