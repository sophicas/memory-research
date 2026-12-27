# Changelog

All notable changes to `memory-research` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Planned
- Phase 2 (gated on maintainer Gate 1 sign-off): Bounded smoke tests and adapters for approved trade/FX/RSS sources.

## [0.2.0-phase1] - 2026-12-27

### Added
- 5 Draft 2020-12 JSON Schemas in `schemas/`: `observation.schema.json` (36 fields + 17 statuses + harmonized `fx_source` null semantics), `source_catalog.schema.json` (27 catalogue fields + 16 rights items), `rights_checklist.schema.json` (16 items), `qualitative_source.schema.json` (strict isolation + blank unapproved X handles), and `snapshot_manifest.schema.json`.
- All-module source catalogues in `config/sources/` (9 trade, 2 FX, 4 filings, 1 blocked prices placeholder, 2 macro, 2 policy) and `config/sources/qualitative/` (SIA, WSTS, SEMI, OECD, plus `blocked` X API v2 with `handles: []`).
- Governance logs: `docs/06_rights_decision_log.md` (pending Gate 1 sign-off) and `docs/07_rejected_sources_log.md` (including Moneyrecipe as unverified discovery lead).
- HS 2022 product taxonomy (`config/taxonomy/product_taxonomy_v1.yaml`) keeping SSD `852351` strictly separate from Memory IC `854232`, and 9-field provenance concordance (`concordance_hs2022_national.csv`) with `UNRESOLVED` slots for unverified national sub-codes.
- Geography model (`config/geography/entities.yaml`, `groups.yaml`, `boundary_map.yaml`) covering all 12 entity categories, EU aggregate vs members guard, and HK/MO/TW/SG explicit separation.
- Natural Earth `1:50m` Admin-0 Countries GeoJSON (`assets/geo/ne_50m_admin_0_countries.geojson`, public domain) with SHA-256 provenance record (`assets/geo/PROVENANCE.md`).
- App config (`config/app.yaml` with locked thresholds, retention caps, `live_ingestion_enabled: false`, `gate_1_approved: false`, pinned `VR-17` formula `sym_pct_diff`), `config/fx/fx_conventions.yaml`, and `config/modules/deferred_modules.yaml`.
- Automated validation suites `tests/test_schemas.py` and `tests/test_configs.py`, plus hardened secret scanner patterns in `tests/test_security_secrets.py`.

### Security
- **Hard stop at Gate 1:** Zero live trade, X, or RSS API calls performed. Only public-domain Natural Earth `1:50m` map vector asset was downloaded.

## [0.1.0-phase0] - 2026-12-27

### Added
- Repository folder scaffold (`docs/`, `config/`, `schemas/`, `assets/geo/`, `frontend/`, `scripts/windows/`, `tests/fixtures/`, `src/memory_intel/*`).
- Root configuration and dependency files: `pyproject.toml`, `requirements.in`, `requirements.txt` (39 pinned packages), `.gitignore` (preserving `frontend/dist/`), `.env.example`, updated `README.md`, and `CHANGELOG.md`.
- Governance and engineering specifications:
  - `docs/01_requirements_decisions.md` (C1–C11 resolutions, locked Q1–Q27, `/grill-me` Rounds 1–3)
  - `docs/02_architecture_spec.md` (layered architecture, `StorageBackend` contract, atomic snapshot swap, backup retention, `qualitative_lead` isolation)
  - `docs/03_data_dictionary.md` (36 observation fields, 17 `observation_status` states, derived/mirror/validation/audit/manifest tables, 13 attributes per field)
  - `docs/04_formula_catalog.md` (financial conventions, USD/FX rules, unit-value guards, formula specs)
  - `docs/05_validation_spec.md` (21 validation rules, quarantine workflow, calibrated triggers)
- Draft bilingual EN ↔ Simplified Chinese glossary (`docs/glossary_en_zh.yaml`, `status: draft`, covering trade, memory technology, supply chain, and financials).
- Security and secrets verification suite (`tests/test_security_secrets.py`).
- GitHub Actions CI workflow (`.github/workflows/ci.yml`) running `pytest -v` on Python 3.12 with read-only permissions.

### Security
- Zero live trade, X, or RSS API calls performed; repository remains pre-Gate 1.
- `.env`, `data/`, and `backups/` excluded via `.gitignore`; `.env.example` contains empty placeholder names only.
