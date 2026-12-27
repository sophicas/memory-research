# 10 — V1 Acceptance Checklist & Definition of Done

**System:** Global Memory Industry Intelligence System (`sophicas/memory-research`)  
**Release Target:** V1.0.0-rc1 (Phase 7 Packaging & Verification, PR #9)  
**Date:** 2026-12-27  
**Approver:** Maintainer (sole approver for all gates including V1 acceptance)  
**Live Server Status:** Strictly bound to `127.0.0.1:8000`, `gate_1_approved: false`, `live_ingestion_enabled: false`  
**Active Demo Snapshot:** `snap_20261227_093750_1829f9` (`data_label: "SYNTHETIC"`, `is_synthetic: true`)

---

## Status Legend

- **PASS** — Verified directly by automated tests, static inspection, or live probe in this repository.
- **GATED / PENDING_GATE_1** — Code/infrastructure implemented and tested offline with synthetic fixtures, but live execution is intentionally blocked until maintainer Gate 1 sign-off (`docs/06_rights_decision_log.md` + `config/app.yaml`).
- **NOT_RUN_IN_LINUX_VM** — Requires target physical environment or manual maintainer action outside this Linux dev VM.

---

## 1. Pull Request History (Phases 0–7)

| PR | Scope | Merge SHA / State |
|---|---|---|
| **PR #1** | `.agents/environment.json` setup | `18240b0` (merged) |
| **PR #2** | Phase 0 — Governance, decisions, specs, draft EN/ZH-CN glossary, CI, secret scanner | `427161c` (merged) |
| **PR #3** | Phase 1 — Draft 2020-12 JSON Schemas, all-module source catalogues, taxonomies, Natural Earth 1:50m, 4 audit fixes | `ec0d964` (merged) |
| **PR #4** | Phase 2 — `BaseSourceAdapter`, rate limiter, retry/backoff, raw store, trade/FX/RSS/X adapters (offline tests) | `12df10c` (merged) |
| **PR #5** | Phase 3 — DuckDB/Parquet `StorageBackend`, normalizer (36 fields / 17 statuses), derived layer, 21 validation rules, 8-key mirror engine | `3eaea54` (merged) |
| **PR #6** | Phase 4 — Snapshot builder w/ SHA-256 manifests, 13-step async refresh orchestrator, stale fallback, append-only hash-chained audit log, backup/restore CLI | `53a225a` (merged) |
| **PR #7** | Phase 5 — Read-only FastAPI backend (`127.0.0.1:8000`) + React/Vite/TS/Tailwind v4/ECharts McKinsey-slate UI (`frontend/dist/` committed) | `88928d5` (merged) |
| **PR #8** | Phase 6 — Self-contained 14-section HTML briefing (inline ECharts, zero CDN), CSV (UTF-8-BOM) & JSON envelope exporters, reproducibility tests | `2f2b721` (merged, includes `f6a5b1f`) |
| **PR #9** | Phase 7 — Windows scripts (`scripts/windows/`), polish fixes (1280px header, `index.html` body class, `corridor_totals` flow key), acceptance & handover docs | *Pending review/merge* |

---

## 2. 18-Point Section 23 Acceptance Checklist

| # | Criterion | Status | Evidence (Files, Tests, Probes) |
|---|---|---|---|
| **1** | Show a clearly scoped real-data trade view | **GATED / PENDING_GATE_1** | UI routes (`/`, `/trade`, `/mirror`, `/evidence`, `/methodology`, `/briefing`, `/operator`) and API endpoints are live and return HTTP `200`, scoped to `HS 854232` baseline + separate `852351` SSD. Real data ingestion is intentionally closed (`gate_1_approved: false`, `live_ingestion_enabled: false`, `POST /api/operator/refresh {"synthetic_fixtures": false}` → HTTP `403`). Unmistakable `SYNTHETIC DATA — DEMO FIXTURE` banner displayed whenever serving demo data. |
| **2** | Preserve source-native observations | **PASS** | `trade_observations_native` preserves all 36 fields including native value, native currency, native product/reporter/partner codes, and raw artifact ID without overwriting native data (`src/memory_intel/storage/`, `src/memory_intel/transforms/normalize.py`, `schemas/observation.schema.json`, `tests/test_storage.py`, `tests/test_schemas.py`). |
| **3** | Display source and retrieval dates | **PASS** | Every observation tracks `source_id`, `dataset_id`, `vintage_id`, `publication_date`, and `retrieval_ts_utc` (`docs/03_data_dictionary.md`, `frontend/src/pages/EvidencePage.tsx`, `src/memory_intel/reporting/templates/executive_briefing.html.j2`). |
| **4** | Preserve missing versus zero | **PASS** | `observed_true_zero` is strictly distinct from `missing`, `unreported`, and `confidential` across schema, storage, validation, and UI (`tests/test_storage.py::test_write_append_read_preserves_null_vs_zero_and_list_columns`, `tests/test_validation.py::test_vr13_missingness_semantics`, `tests/test_validation.py::test_vr14_true_zero_and_sudden_drop`). |
| **5** | Separate blocked and error states | **PASS** | Distinct `blocked` and `source_error` enum values across all 17 `observation_status` states; `qual_x_api_v2` remains strictly `blocked` (`schemas/qualitative_source.schema.json`, `tests/test_schemas.py::test_qualitative_schema_enforces_blocked_status_constraints`, `tests/test_adapters.py`). |
| **6** | Preserve classifications | **PASS** | `classification_system` and `classification_revision` preserved per record; HS 2022 baseline kept separate from national extensions and SSD `852351` (`config/taxonomy/product_taxonomy_v1.yaml`, `config/taxonomy/concordance_hs2022_national.csv`, `tests/test_validation.py::test_vr07_product_code_and_ssd_separation`, `tests/test_validation.py::test_vr08_classification_version_and_break`). |
| **7** | Detect incompatible records | **PASS** | All 21 validation rules (`VR-01` through `VR-21`) implemented and unit tested (`src/memory_intel/validation/`, `tests/test_validation.py`). Missing FX is tagged `incompatible_currency` without carry-forward. |
| **8** | Prevent invalid aggregations | **PASS** | Unit-value guards suppress `<= 0`, missing, or differing units (`kg` vs `pieces`); re-exports excluded from headline direct exports by default; EU aggregate vs member double-counting guarded; `corridor_totals` keyed by `(reporter, partner, flow)` (`src/memory_intel/reporting/html_briefing.py`, `tests/test_exports_repro.py::test_briefing_corridors_separate_export_and_import_flows`, `config/geography/groups.yaml`). |
| **9** | Show coverage and gaps | **PASS** | Coverage %, missing/suppressed counts, and non-mappable entities (`World`, `Areas, nes`, `Confidential`) displayed in Executive Overview side rail, `/trade`, `/evidence`, and HTML briefing (`frontend/src/pages/`, `src/memory_intel/reporting/html_briefing.py`). |
| **10** | Show stale data after failed refresh | **PASS** | 13-step async refresh orchestrator falls back to `last_good` snapshot and flags `stale` sources after grace window (`> 15 days`) (`src/memory_intel/orchestration/`, `tests/test_snapshots_stale.py::test_13_step_async_orchestrator_stale_fallback_and_restore_roundtrip`, `tests/test_snapshots_stale.py::test_is_source_stale_respects_grace_days`). |
| **11** | Reproduce a report from retained permitted inputs | **PASS** | Deterministic HTML briefing, CSV, and JSON exports pinned to `snapshot_id` + `manifest_sha256` produce identical SHA-256 hashes for fixed `generated_ts` (`tests/test_exports_repro.py::test_html_briefing_reproducibility_sha256_parity`). |
| **12** | Link headlines to source records | **PASS** | Every KPI, chart, and table row drills into `/evidence` displaying raw native fields, derived fields, formula, FX rate, vintage, retrieval timestamp, source URL, licence status, and caveats (`frontend/src/pages/EvidencePage.tsx`, `src/memory_intel/api/app.py`). |
| **13** | Export filtered data with caveats | **PASS** | Filtered CSV exporter supports `--bom` (UTF-8-BOM for Excel on Windows) and `--include-caveats-header` with formula-injection sanitization (`sanitize_csv_cell`); JSON exporter wraps records in metadata envelope (`src/memory_intel/reporting/exporters.py`, `tests/test_exports_repro.py::test_fastapi_export_endpoints`, `tests/test_exports_repro.py::test_cli_export_commands`). |
| **14** | Show mirror differences without silently reconciling | **PASS** | Strict 8-key mirror comparison engine keeps FOB and CIF separate, computes symmetric % diff (`sym_pct_diff`), never subtracts freight/insurance estimates silently, and surfaces unmatched/incompatible pairs (`src/memory_intel/mirror/`, `tests/test_mirror.py`, `/mirror` route). |
| **15** | Keep a visible refresh and validation log | **PASS** | Append-only hash-chained audit log, reversible overrides, deletion log, quarantined records, and refresh status surfaced on `/operator` (`src/memory_intel/core/audit.py`, `tests/test_snapshots_stale.py::test_audit_log_hash_chain_and_tamper_detection`, `frontend/src/pages/OperatorPage.tsx`). |
| **16** | Rebuild from retained inputs where rights permit | **PASS** | Local zip backup (last 5 retained in `backups/` outside `data/`) and safe restore with zip-slip rejection + SHA-256 hash verification (`scripts/cli.py backup|restore`, `tests/test_snapshots_stale.py::test_backup_rotation_keep_5_and_zip_slip_rejection`, `tests/test_snapshots_stale.py::test_cli_demo_snapshot_backup_and_restore`). |
| **17** | Explain known limitations | **PASS** | Documented explicitly across `docs/06_rights_decision_log.md`, `docs/07_rejected_sources_log.md`, `docs/08_research_methodology.md`, HTML briefing limitation sections, and Deferred Modules bar (`config/modules/deferred_modules.yaml`). |
| **18** | Avoid unsupported claims | **PASS** | Evidence tags (`OBSERVED`, `CALCULATED`, `ESTIMATED`, `INTERPRETATION`, `SYNTHETIC`) embedded in briefings and UI; forecasting and investment opinions deferred (`config/modules/deferred_modules.yaml`, `tests/test_exports_repro.py::test_html_briefing_has_print_css_and_provenance_labels`). |

---

## 3. 11-Point Definition of Done

| # | Criterion | Status | Evidence / Notes |
|---|---|---|---|
| **1** | The specification is approved. | **PASS** | Locked decisions Q1–Q27 & `/grill-me` Rounds 1–3 recorded in `docs/01_requirements_decisions.md` (PR #2). |
| **2** | The source and rights catalogue is complete for the selected pilot. | **PASS** | All-module source catalogues (27 fields + 16 rights items) and `qualitative_lead` registry complete in `config/sources/` and validated by `tests/test_schemas.py` & `tests/test_configs.py`. |
| **3** | The pilot data is permitted and traceable. | **GATED / PENDING_GATE_1** | Real API ingestion is closed until maintainer Gate 1 sign-off in `docs/06_rights_decision_log.md`. `qual_x_api_v2` remains strictly `blocked`. Only explicitly labelled synthetic demo fixtures (`snap_20261227_093750_1829f9`) are loaded locally. |
| **4** | The observation schema and data dictionary are approved. | **PASS** | `schemas/observation.schema.json` (36 fields, 17 statuses) and `docs/03_data_dictionary.md` verified by `tests/test_schemas.py`. |
| **5** | Validation rules are tested. | **PASS** | All 21 validation rules (`VR-01`–`VR-21`) and quarantine persistence tested in `tests/test_validation.py`. |
| **6** | The dashboard passes interaction, accessibility and responsive checks. | **PARTIAL / NOT_RUN_IN_LINUX_VM** | TypeScript (`npx tsc --noEmit`) and Vite production build (`npm run build`) pass cleanly. Live HTTP `200` probes pass on all 7 SPA routes and API endpoints; earlier browser visual verification confirmed zero console errors on `/`, `/trade`, `/mirror`, `/operator` and triggered the McKinsey editorial slate redesign + 1280px header tightening (`Layout.tsx`). **Automated Playwright viewport suite (1440/1024/768/390 + axe a11y) was NOT run** because Playwright (`python playwright` and `ms-playwright` cache) is not installed in this Linux VM. |
| **7** | Reports reproduce from the same snapshot as the dashboard. | **PASS** | Verified via `tests/test_exports_repro.py::test_html_briefing_reproducibility_sha256_parity` and live `/api/briefing/html`, `/api/exports/csv?bom=true`, `/api/exports/json` probes returning HTTP `200`. |
| **8** | Failure and recovery have been tested. | **PASS** | Stale fallback, backup rotation (keep 5), zip-slip rejection, hash-chain tamper detection, and CLI restore roundtrip verified in `tests/test_snapshots_stale.py`. |
| **9** | The owner has reviewed the limitations. | **NOT_RUN_IN_LINUX_VM** | Pending maintainer final human review of V1 limitations, ZH-CN draft glossary (`docs/glossary_en_zh.yaml`), and physical Windows 10/11 launcher test (`scripts/windows/setup.ps1`, `run.bat`). |
| **10** | Maintenance ownership and cadence are documented. | **PASS** | Documented in `docs/09_refresh_runbook.md`, `docs/11_monthly_briefing_process.md`, and `docs/12_maintenance_handover.md`. |
| **11** | Future modules have explicit entry gates. | **PASS** | Deferred modules (`config/modules/deferred_modules.yaml`) and Phase 8 post-V1 expansion roadmap with explicit entry gates documented in `docs/12_maintenance_handover.md`. |

---

## 4. Verification Summary (2026-12-27)

- **Frontend Typecheck & Build:** `npx tsc --noEmit && npm run build` inside `frontend/` — **PASS** (`dist/index.html` 0.47 kB, `dist/assets/index-bK8ZIkIP.css` 30.28 kB, `dist/assets/index-CBY1Sz_N.js` 1,538.32 kB, built in 10.31s).
- **Full Test Suite:** `/home/antigravity/.venv/bin/pytest -v` — **137 passed** (see PR #9 / `handoff.md` for exact run output).
- **Live Server Probes (`http://127.0.0.1:8000`):**
  - `GET /api/health`, `/api/overview`, `/api/methodology`, `/api/briefing/html`, `/api/exports/csv?bom=true`, `/api/exports/json` → **HTTP 200**
  - `GET /`, `/trade`, `/mirror`, `/evidence`, `/methodology`, `/briefing`, `/operator` → **HTTP 200**
  - `POST /api/operator/refresh {"synthetic_fixtures": false}` → **HTTP 403** (Gate 1 closed enforcement verified)
- **Automated Playwright Viewport Suite:** **NOT_RUN_IN_LINUX_VM** (Playwright not installed; `/usr/bin/google-chrome` present, no `ms-playwright` cache).
- **Physical Windows 10/11 Execution:** **NOT_RUN_IN_LINUX_VM** (Scripts verified statically by `tests/test_windows_scripts.py`).
- **Maintainer ZH-CN Glossary Approval:** **PENDING** (`docs/glossary_en_zh.yaml` remains `status: draft`; ZH-CN toggle remains disabled in UI).
