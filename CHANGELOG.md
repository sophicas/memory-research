# Changelog

All notable changes to `memory-research` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Planned
- Phase 1: JSON Schemas (`schemas/*.schema.json`), all-module source catalogues (`config/sources/`), rights/rejected logs (`docs/06`–`07`), HS 2022 product taxonomy + concordances, geography model, Natural Earth `1:50m` provenance, `config/modules/deferred_modules.yaml`, and `config/app.yaml`.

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
