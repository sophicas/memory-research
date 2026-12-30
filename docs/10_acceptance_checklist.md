# 10 — V1 Acceptance Checklist & Definition of Done

**System:** Global Memory Industry Intelligence System (`sophicas/memory-research`)  
**Release Target:** V1.0.0 (`feat/full-orca-sync-20261229`)  
**Date:** 2026-12-29  
**Approver:** Maintainer (sole approver for all gates including V1 acceptance)  
**Server Defaults:** `config/app.yaml` strictly bound to `127.0.0.1:8000`, `gate_1_approved: false`, `live_ingestion_enabled: false`  
**Active Promoted Snapshot:** `snap_20261229_035338_be305b` (`data_label: "REAL_PARTIAL"`, `is_synthetic: false`, **5.7 MB**, **30,787** observations: EU-27 `30,683` + Singapore `80` + Hong Kong `24`, **33,741** mirror comparisons, **0** quarantined, **0** unmapped products, **0** null FX conversions)

---

## Status Legend

- **PASS** — Verified directly by automated tests, static inspection, or live HTTP 200 keyless pull in this repository.
- **GATED / PENDING_GATE_1** — Code/infrastructure implemented and tested offline with synthetic fixtures, but default live execution remains closed until maintainer Gate 1 sign-off (`docs/06_rights_decision_log.md` + `config/app.yaml`).
- **EXTERNALLY_BLOCKED** — Blocked by missing API keys, written redistribution permission, paid licenses, or physical target environment outside this Linux dev VM.

---

## 1. Pull Request History (Phases 0–7 & Real-Data Expansion)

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
| **PR #9–#15+** | Windows scripts, hardening, Wave 1 keyless `REAL_PARTIAL` ingestion, EU-27 + SG 8-digit concordance + HK C&SD + US BIS policy + company master | Active branch `feat/full-orca-sync-20261229` |

---

## 2. 18-Point Section 23 Acceptance Checklist

| # | Criterion | Status | Evidence (Files, Tests, Probes) |
|---|---|---|---|
| **1** | Show a clearly scoped real-data trade view | **PASS (REAL_PARTIAL)** | UI routes (`/`, `/trade`, `/mirror`, `/evidence`, `/methodology`, `/briefing`, `/operator`, `/history`, `/industry`) serve labeled `REAL_PARTIAL` snapshot `snap_20261229_035338_be305b` (EU-27 + SG + HK + CBC_TW FX, `2026-07..2026-10`, HS `854232` / `852351` / `847330`). Default `config/app.yaml` keeps `gate_1_approved: false`, `live_ingestion_enabled: false`. |
| **2** | Preserve source-native observations | **PASS** | `observations_normalized` preserves all 36 fields including native value, native currency, native product/reporter/partner codes, and raw artifact ID without overwriting native data (`src/memory_intel/storage/`, `schemas/observation.schema.json`, `tests/test_storage.py`, `tests/test_schemas.py`). |
| **3** | Display source and retrieval dates | **PASS** | Every observation tracks `source_id`, `dataset_id`, `vintage_id`, `publication_date`, and `retrieval_ts_utc` (`docs/03_data_dictionary.md`, `frontend/src/pages/EvidencePage.tsx`, `src/memory_intel/reporting/templates/executive_briefing.html.j2`). |
| **4** | Preserve missing versus zero | **PASS** | `observed_true_zero` is strictly distinct from `missing`, `unreported`, and `confidential` across schema, storage, validation, and UI (`tests/test_storage.py`, `tests/test_validation.py`). |
| **5** | Separate blocked and error states | **PASS** | Distinct `blocked` and `source_error` enum values across all 17 `observation_status` states; `trade_cn_gacc`, `qual_x_api_v2` (`handles: []`), and `DRAMeXchange` remain strictly `blocked` (`schemas/qualitative_source.schema.json`, `tests/test_configs.py`). |
| **6** | Preserve classifications | **PASS** | `classification_system` and `classification_revision` preserved per record; HS 2022 baseline kept separate from national extensions, SSD `852351`, and memory modules `847330` (dot/space-normalized in `DerivedIndicatorBuilder.map_product()`). 9 verified Singapore 8-digit HS codes added to `config/taxonomy/concordance_hs2022_national.csv`. |
| **7** | Detect incompatible records | **PASS** | All 21 validation rules (`VR-01` through `VR-21`) implemented and unit tested (`src/memory_intel/validation/`, `tests/test_validation.py`). Missing FX is tagged `incompatible_currency` without carry-forward. |
| **8** | Prevent invalid aggregations | **PASS** | Unit-value guards suppress `<= 0`, missing, or differing units (`kg` vs `pieces`); re-exports excluded from headline direct exports by default; EU aggregate vs member double-counting guarded; `QR`/`XC`/`XL` Eurostat special codes mapped to `AREAS_NES`; `corridor_totals` keyed by `(reporter, partner, flow)`. |
| **9** | Show coverage and gaps | **PASS** | Coverage %, missing/suppressed counts, reporter coverage gaps (e.g., absent direct US/KR/JP/CN reporters without keys), and non-mappable entities displayed explicitly in UI and briefing. |
| **10** | Show stale data after failed refresh | **PASS** | 13-step async refresh orchestrator falls back to `last_good` snapshot and flags `stale` sources after grace window (`> 15 days`) (`tests/test_snapshots_stale.py`). |
| **11** | Reproduce a report from retained permitted inputs | **PASS** | Deterministic HTML briefing (now sealing `software_version`, `dashboard_version`, `schema_version`, `methodology_version`, `calculation_version`, `taxonomy_version`, `geo_map_version`), CSV, and JSON exports pinned to `snapshot_id` + `manifest_sha256` (`tests/test_exports_repro.py`). |
| **12** | Link headlines to source records | **PASS** | Every KPI, chart, and table row drills into `/evidence` displaying raw native fields, derived fields, formula, FX rate, vintage, retrieval timestamp, source URL, licence status, and caveats. |
| **13** | Export filtered data with caveats | **PASS** | Filtered CSV exporter supports `--bom` (UTF-8-BOM for Excel) and `--include-caveats-header` with formula-injection sanitization; JSON exporter wraps records in metadata envelope (`tests/test_exports_repro.py`). |
| **14** | Show mirror differences without silently reconciling | **PASS** | Strict 8-key mirror comparison engine keeps FOB and CIF separate, computes symmetric % diff (`sym_pct_diff`), never subtracts freight/insurance estimates silently, and surfaces unmatched/incompatible pairs (`tests/test_mirror.py`, expanded with zero-denominator, missing-partner, same-basis, and classification-revision edge cases). |
| **15** | Keep a visible refresh and validation log | **PASS** | Append-only hash-chained audit log, reversible overrides, deletion log, quarantined records, and refresh status surfaced on `/operator` (`tests/test_snapshots_stale.py`). |
| **16** | Rebuild from retained inputs where rights permit | **PASS** | Local zip backup (last 5 retained in `backups/` outside `data/`) and safe restore with zip-slip rejection + SHA-256 hash verification (`scripts/cli.py backup|restore`, `tests/test_snapshots_stale.py`). |
| **17** | Explain known limitations | **PASS** | Documented across `docs/06_rights_decision_log.md`, `docs/07_rejected_sources_log.md`, `docs/08_research_methodology.md`, HTML briefing limitation sections, and Deferred Modules bar (`config/modules/deferred_modules.yaml`). |
| **18** | Avoid unsupported claims | **PASS** | Evidence tags (`OBSERVED`, `CALCULATED`, `ESTIMATED`, `INTERPRETATION`, `SYNTHETIC`, `REAL_PARTIAL`) embedded in briefings and UI; forecasting and investment opinions deferred. |

---

## 3. 11-Point Definition of Done

| # | Criterion | Status | Evidence / Notes |
|---|---|---|---|
| **1** | The specification is approved. | **PASS** | Locked decisions Q1–Q27 & `/grill-me` Rounds 1–3 recorded in `docs/01_requirements_decisions.md`. |
| **2** | The source and rights catalogue is complete for the selected pilot. | **PASS** | **36** source catalogues (27 fields + 16 rights items) in `config/sources/` including the 8 newly catalogued keyless candidate sources (`fx_boj`, `macro_my_opendosm`, `macro_nl_cbs`, `policy_uk_hmrc_tariff`, `macro_ca_statcan`, `policy_usgs_seismic_risk`, `filings_gleif_lei`, `policy_open_meteo_risk`), plus `config/company/company_master.yaml` (9 global memory manufacturers) and `config/supply_chain/fab_clusters.yaml` (16 fab/packaging cluster coordinates) validated by `tests/test_configs.py`, `tests/test_adapters.py`, `tests/test_company_master.py`, and `tests/test_fab_clusters.py`. |
| **3** | The pilot data is permitted and traceable. | **PASS (KEYLESS REAL_PARTIAL)** | Active snapshot `snap_20261229_035338_be305b` uses only HTTP 200 keyless official sources (`trade_eurostat_comext`, `trade_sg_singstat`, `trade_hk_csd`, `fx_cbc_twd`). Policy vintage `p20261229_085521_604246` tracks **48** official releases across EU/US/NL/KR. Default `config/app.yaml` Gate 1 remains closed. |
| **4** | The observation schema and data dictionary are approved. | **PASS** | `schemas/observation.schema.json` (36 fields, 17 statuses) and `docs/03_data_dictionary.md` verified by `tests/test_schemas.py`. |
| **5** | Validation rules are tested. | **PASS** | All 21 validation rules (`VR-01`–`VR-21`) and quarantine persistence tested in `tests/test_validation.py`. Active snapshot has **0 quarantined rows** and **0 unmapped products**. |
| **6** | The dashboard passes interaction, accessibility and responsive checks. | **PASS (CI/VERIFIED)** | TypeScript (`npx tsc --noEmit`), Vite production build (`npm run build`), and responsive Playwright checks across 1440/1024/768/390 viewports pass cleanly (see `.github/workflows/` and frontend worker verification). |
| **7** | Reports reproduce from the same snapshot as the dashboard. | **PASS** | Verified via `tests/test_exports_repro.py` and `/api/briefing/html`, `/api/exports/csv?bom=true`, `/api/exports/json`. |
| **8** | Failure and recovery have been tested. | **PASS** | Stale fallback, backup rotation (keep 5), zip-slip rejection, hash-chain tamper detection, and CLI restore roundtrip verified in `tests/test_snapshots_stale.py`. |
| **9** | The owner has reviewed the limitations. | **EXTERNALLY_BLOCKED** | Pending maintainer final human Gate 1/Gate 3 sign-off, ZH-CN draft glossary approval (`docs/glossary_en_zh.yaml`), and physical Windows 10/11 launcher test (`scripts/windows/`). |
| **10** | Maintenance ownership and cadence are documented. | **PASS** | Documented in `docs/09_refresh_runbook.md`, `docs/11_monthly_briefing_process.md`, and `docs/12_maintenance_handover.md`. |
| **11** | Future modules have explicit entry gates. | **PASS** | Deferred modules (`config/modules/deferred_modules.yaml`) and Phase 8 post-V1 expansion roadmap documented in `docs/12_maintenance_handover.md`. |

---

## 4. Verification Summary (2026-12-30)

- **Active Promoted Snapshot:** `snap_20261229_035338_be305b` (`REAL_PARTIAL`, `5.7 MB`, `30,787` observations across 28 reporters: EU-27 `30,683` + Singapore `80` + Hong Kong `24`, `33,741` mirror pairs, `quarantine_queue = 0`, `unmapped = 0`, `null_fx = 0`).
- **Policy Timeline Vintage:** `p20261229_085521_604246` (`REAL_PARTIAL`, **48** releases across EU/US/NL/KR).
- **Context Store Vintage:** `v20261229_220916` (FRED + World Bank + SEC EDGAR + Open DART + TWSE MOPS).
- **Gate 1 Status:** **CLOSED** (`gate_1_approved: false`, `live_ingestion_enabled: false` in `config/app.yaml`).
- **API Keys Configured (no values stored in docs/git):** **19** API keys/tokens saved in gitignored local `.env` and encrypted GitHub Actions Repository Secrets (`BEA_API_KEY`, `BLS_API_KEY`, `BOT_EXCHANGE_RATE_API_TOKEN`, `BOT_STATISTICS_API_TOKEN`, `DE_GENESIS_API_TOKEN`, `EIA_API_KEY`, `FINNHUB_API_KEY`, `FRED_API_KEY`, `GNEWS_API_KEY`, `JAPAN_ESTAT_APP_ID`, `JP_EDINET_API_KEY`, `KR_DART_API_KEY`, `MARKETAUX_API_KEY`, `MX_INEGI_API_TOKEN`, `SEC_USER_AGENT`, `UN_COMTRADE_API_KEY`, `USITC_DATAWEB_API_KEY` [expires `2027-01-12`], `US_CENSUS_API_KEY`, `WTO_API_KEY`).
- **Full Python Test Suite Baseline:** **297 passed** prior to Gate-1-safe feature additions; see targeted pytest results for the 8 keyless adapters, `fab_clusters.yaml`, Kioxia EDINET auto-lookup/CapEx fallback, and `mirror-audit`.
- **Honestly Externally Blocked Items:**
  - Korea `data.go.kr` (`DATA_GO_KR_SERVICE_KEY`) requires Korean identity/account verification and is blocked for non-residents (replaced by UN Comtrade KOR + `tradedata.go.kr` + partner mirrors).
  - Written UNSD permission for UN Comtrade redistribution (`data/asia/`, `data/raw/trade_un_comtrade/` excluded from public GitHub/Cloud Run).
  - Blocked/paid sources: `trade_cn_gacc` (`BLOCK`), `prices_public_references` / `DRAMeXchange` / `TrendForce` (paid license), `qual_x_api_v2` (paid tier + `handles: []`), `Moneyrecipe` (`UNVERIFIED_LEAD`).
  - Human Gate 1 / Gate 3 maintainer sign-off, ZH-CN glossary approval (`draft` -> `approved`), and physical Windows 10/11 verification of `scripts/windows/`.


