# Changelog

All notable changes to `memory-research` will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Local review candidate
- Exclude overlapping EU partner subtotals from additive metrics and separate member and aggregate builds.
- Accept bounded Wave 1 month ranges and record incomplete coverage. Expose snapshot validation details in health.
- Add offline candidate request checks, explicit refresh vintage, per-page provenance and e-Stat continuation validation.
- Add map keyboard checks, mobile layout checks and overview failure recovery tests. Point import arrows toward the reporter.


### Planned (Phase 8 — Post-V1, Gated)
- Live trade/FX/RSS ingestion after maintainer Gate 1 sign-off (`docs/06_rights_decision_log.md`).
- Paid X API v2 activation only if explicitly approved with `X_BEARER_TOKEN` in local `.env` (remains `blocked`).
- Non-trade modules (company financials, supply chain/capacity, demand context, prices/cycle, macro/policy), hosted access, and forecasting/rating layers (`docs/12_maintenance_handover.md`).
- V1.1 items: local bookmarks/notes, live ZH-CN toggle (pending glossary approval), optional Windows Task Scheduler automation.

## [1.0.0-rc1-phase7] - 2026-12-27

### Added
- Windows 10/11 zero-admin, user-scoped packaging scripts in `scripts/windows/`: `setup.ps1` (`py -3.12`, pinned `requirements.txt`, preserves existing `.env`, checks `frontend/dist/index.html`, builds demo snapshot if absent), `start.ps1` (strictly `127.0.0.1:8000`, opens default browser), and `run.bat` wrapper.
- Windows script static verification suite `tests/test_windows_scripts.py`.
- Evidence-backed 18-point Section 23 Acceptance Checklist and 11-point Definition of Done (`docs/10_acceptance_checklist.md`).
- Maintenance handover guide covering Windows/Linux operations, backups/restore, source/taxonomy updates, Gate 1 sign-off procedure, and Phase 8 deferred roadmap (`docs/12_maintenance_handover.md`).
- Unit test `test_briefing_corridors_separate_export_and_import_flows` in `tests/test_exports_repro.py`.

### Fixed
- Tightened top-bar header spacing/padding in `frontend/src/components/Layout.tsx` so all nav items and the `EN / 中文` toggle fit cleanly without horizontal overflow at 1280px and 1440px.
- Replaced legacy dark body classes in `frontend/index.html` with `bg-[#f7f8fa] text-[#051c2c] antialiased` to match the McKinsey editorial slate theme (eliminates dark flash on load).
- Keyed `corridor_totals` by `(rep_code, par_code, flow)` in `src/memory_intel/reporting/html_briefing.py` (with `flow` tie-breaker) so export and import rows between the same pair are never conflated (Phase 6 Reviewer M1).

### Changed
- Rebuilt and committed `frontend/dist/` after polish updates.
- Updated `README.md` status, Windows Quickstart, and links to `docs/06`–`docs/12`.

## [0.7.0-phase6] - 2026-12-27 (PR #8, `2f2b721`)

### Added
- Self-contained 14-section Executive HTML Briefing generator (`src/memory_intel/reporting/html_briefing.py`, `executive_briefing.html.j2`) embedding **Apache ECharts inline (zero CDN)** with `@media print` CSS and explicit provenance labels (`OBSERVED`, `CALCULATED`, `ESTIMATED`, `INTERPRETATION`, `SYNTHETIC`).
- Filtered CSV exporter (`--bom` UTF-8-BOM option, `--include-caveats-header`, formula-injection sanitization) and JSON envelope exporter (`src/memory_intel/reporting/exporters.py`).
- CLI export subcommands (`export-briefing`, `export-csv`, `export-json`) and FastAPI endpoints (`/api/briefing/html`, `/api/exports/csv`, `/api/exports/json`).
- Reproducibility & export test suite (`tests/test_exports_repro.py`).
- Documentation: `docs/08_research_methodology.md` and `docs/11_monthly_briefing_process.md`.

## [0.6.0-phase5] - 2026-12-27 (PR #7, `88928d5`)

### Added
- Read-only FastAPI snapshot backend strictly bound to `127.0.0.1:8000` (`src/memory_intel/api/`), async refresh trigger (returns HTTP `403` for live ingestion while Gate 1 closed).
- React + Vite + TypeScript + Tailwind CSS v4 + Lucide + TanStack Table + Apache ECharts frontend (`frontend/`) implementing `/`, `/trade`, `/mirror`, `/evidence`, `/methodology`, `/briefing`, and `/operator` with compiled `frontend/dist/` committed to Git.
- Cohesive McKinsey-inspired editorial slate redesign, Natural Earth `1:50m` choropleth map with non-mappable side rail, muted-ochre unmistakable `SYNTHETIC DATA — DEMO FIXTURE` banner, and negative currency formatting (`-$2.0M`).
- API tests in `tests/test_web_api.py`.

## [0.5.0-phase4] - 2026-12-27 (PR #6, `53a225a`)

### Added
- Snapshot builder with SHA-256 manifest hashing, atomic promotion, and `last_good` pointer (`src/memory_intel/snapshots/`).
- 13-step async refresh orchestrator with stale fallback (`> 15 days` grace) and failure task generation (`src/memory_intel/orchestration/`).
- Append-only hash-chained audit log, reversible overrides, and deletion log (`src/memory_intel/core/audit.py`).
- Automatic local zip backup (retains last 5 in `backups/` outside `data/`) + safe restore with zip-slip rejection (`scripts/cli.py backup|restore|snapshots|build-demo-snapshot|refresh`).
- Documentation (`docs/09_refresh_runbook.md`) and tests (`tests/test_snapshots_stale.py`).

## [0.4.0-phase3] - 2026-12-27 (PR #5, `3eaea54`)

### Added
- Replaceable `StorageBackend` ABC with DuckDB/Parquet implementation (`src/memory_intel/storage/`).
- Source-native normalizer preserving 36 fields and all 17 `observation_status` states (`src/memory_intel/transforms/normalize.py`).
- FX conversion & derived indicator layer with strict unit-value guards and `incompatible_currency` handling (`src/memory_intel/transforms/`).
- All 21 validation rules (`VR-01`–`VR-21`) and persistent quarantine queue (`src/memory_intel/validation/`).
- Strict 8-key mirror comparison engine keeping FOB/CIF separate with symmetric % diff (`src/memory_intel/mirror/`).
- Synthetic fixtures (`tests/fixtures/`) and test suites (`test_storage.py`, `test_validation.py`, `test_mirror.py`, `test_mappings.py`, etc.).

## [0.3.0-phase2] - 2026-12-27 (PR #4, `12df10c`)

### Added
- `BaseSourceAdapter`, rate limiter, retry/backoff, and immutable raw artifact store (`src/memory_intel/ingestion/`).
- Adapters for trade, FX, free RSS, and official X API v2 (kept strictly `blocked`), with offline mocked tests (`tests/test_adapters.py`).

## [0.2.0-phase1] - 2026-12-27 (PR #3, `ec0d964`)

### Added
- 5 Draft 2020-12 JSON Schemas in `schemas/` (`observation`, `source_catalog`, `rights_checklist`, `qualitative_source`, `snapshot_manifest`) + audit fixes (Taiwan `ADM0_A3`/`ISO_A3_EH`, tightened `blocked` schema, deduplicated `rights_checklist`, `date-time` format checker).
- All-module source catalogues in `config/sources/` and `config/sources/qualitative/` (`qual_x_api_v2` strictly `blocked`, `handles: []`).
- Governance logs (`docs/06_rights_decision_log.md`, `docs/07_rejected_sources_log.md`), HS 2022 taxonomy (`product_taxonomy_v1.yaml`), geography model, Natural Earth `1:50m` GeoJSON + `PROVENANCE.md`, `config/app.yaml`, `fx_conventions.yaml`, `deferred_modules.yaml`.
- Validation suites `tests/test_schemas.py` and `tests/test_configs.py`.

## [0.1.0-phase0] - 2026-12-27 (PR #2, `427161c`)

### Added
- Repository scaffold, `pyproject.toml`, `requirements.in`, pinned `requirements.txt`, `.gitignore`, `.env.example`, `README.md`, `CHANGELOG.md`.
- Core specs: `docs/01_requirements_decisions.md` through `docs/05_validation_spec.md` and draft EN ↔ ZH-CN glossary (`docs/glossary_en_zh.yaml`).
- Secret scanner (`tests/test_security_secrets.py`) and GitHub Actions CI workflow (`.github/workflows/ci.yml`).
