# Global Memory Industry Intelligence System · 30 December 2026

Active branch: `feat/full-orca-sync-20261229` (base `93b0d09`, cleanly synced with `main` upon release). Gate 1 remains closed (`gate_1_approved: false`, `live_ingestion_enabled: false`). Cloud Run Starter Tier deployment auth is live via `auth/access_token_file` (project `avian-lacing-ptpdm`, region `asia-southeast1`, service `memory-intel-dashboard`).

## Completed Work (2026-12-30 Session — Bug Fixes, Perf, Features & Bundle Fix)

- **Backend Bug Fixes & Perf (`src/memory_intel/api/`):**
  - B1 (`500→400` on invalid `snapshot_id`), B2 (`200→404` on missing `snapshot_id`), B6 (structured `/api/context` unavailable entries), B8 (thread-safe `SnapshotReader` lock + cache generation), B10 (normalized cache keys on `/api/trade/history`).
  - O3 (true streaming JSON export on `/api/exports/json`), O5 (`_overview_cache` reuse on `/api/briefing`), O6 (optional pagination on `/api/operator/quarantine`), O7 (immutable flag SVG caching), O8 (single-pass DuckDB facets).
- **Frontend Bug Fixes & Perf (`frontend/src/`):**
  - B3 (bilingual `ErrorBoundary`), B4/B5 (`OperatorPage` fetch error surfacing + poll churn fix), B7 (`exitFullscreen` guard), B9 (cancellation guards on Briefing/Mirror/Evidence), B11 (env-neutral footer).
  - O1 (`echarts/core` tree-shaking dropping main JS chunk `1,470.65 kB → 1,032.14 kB`, `-29.8%` raw / `-29.4%` gzip; main chunk `index-Db6aZ0K2.js`), O2 (canvas instance reuse), O9 (`Globe3D` `featureByCode` Map).
- **Gate-1-Safe Features & Docs:**
  - Registered 8 keyless candidate adapters in `src/memory_intel/ingestion/adapters/context_keyless.py` (all failing closed under Gate 1).
  - Added `config/supply_chain/fab_clusters.yaml` (16 clusters, coordinates and structural linkage only — no synthetic capacity/revenue).
  - Added Kioxia EDINET `find_latest_edinet_doc()` auto-lookup with cash-flow CapEx fallback in `src/memory_intel/orchestration/filings.py`.
  - Added `mirror-audit` CLI subcommand in `src/memory_intel/reporting/mirror_audit.py` (strictly separates FOB/CIF valuation bases).
  - Reconciled `docs/10_acceptance_checklist.md` and `config/modules/deferred_modules.yaml`.
  - Fixed root-anchored `.gcloudignore` and skipped `node_modules` in `scripts/prepare_cloud_run_bundle.py` so `src/memory_intel/backups/` is preserved in Cloud Run bundles.

## Completed Work (Prior M1–M6a)

- **Baseline & Integration (M1):** Fast-forwarded `feat/full-orca-sync-20261229` to `afa3829`. Confirmed `config/app.yaml` Gate 1 closed (`false`/`false`).
- **Data Consistency & Double-Counting Fixes (M2):**
  - Eliminated 2× double-counting on `trade_sg_singstat` (`2026-10`) by adding strict-prefix HS parent-vs-child deduplication (`hs_parent_overlaps_disjoint_children`) to `src/memory_intel/derived/metrics.py:resolve_disjoint_rows()`.
  - Verified all 4,645 unmapped partner rows in `trade_observations_derived.parquet` are legitimate Eurostat aggregate/special codes (`EXT_*`/`INT_*`/`QW`/`QV`/`QS`/`QP`); 0 sovereign ISO codes unmapped.
  - Added `product_scope_summary` and per-item `product_scope` / `share_denominator` metadata to `/api/overview` and `/api/overview/history` separating `854232` (`core_memory`), `852351` (`adjacent_storage`), and `847330` (`broad_proxy`).
  - Aligned `config/sources/trade_cn_gacc.yaml` to `status: blocked` (matching `retirement_status: blocked` and `decision_status: denied`).
- **Data Queue & Live Preflights (M3):**
  - Refreshed World Bank annual proxies into `data/context/` (subsequently upgraded to `v20261229_220916`). Note `TWN` is absent from World Bank v2 and `CHN` `NV.IND.MANF.KD.ZG` is all-null.
  - Validated all **6/6** Japan e-Stat `getMetaInfo` tables live (HTTP 200 / API status `0`, saved under gitignored `data/estat_metadata/`), passing `monthly_plan()` for both `854232` and `852351` (plus 12/12 months on `0004049306`). Verified `854232` has 6 HS9 export vs 7 HS9 import codes; `2026` tables remain **確報** / **確速** (preliminary Nov 2026 imports).
  - Preflighted **US Census HS10** (4/4 HTTP 200 on `2026-10`), **USITC DataWeb** (`/dataweb/api/v2/`, 3/3 valid paths HTTP 200), and **ECB FX** (`EXR/M.USD.EUR.SP00.A`, `119/119` months `2017-01`–`2026-11`, `missing: []`).
- **Company Financials & CapEx Enhancement (M3b):**
  - Extended `src/memory_intel/orchestration/filings.py:parse_dart()` to extract Open DART `sj_div='CF'` `Capex` and `Operating cash flow`.
  - Upgraded active context to **`data/context/v20261229_220916.json`** (`14` series [4 FRED monthly + 10 World Bank annual], `20` policy, **`89` financial records**, `unavailable: []`, 0 secret leaks; rollback `v20261229_220403.json` & `v20261229_082127.json` preserved). Merged `/api/context` returns `120` financials and `48` policy items.
  - Verified Samsung Electronics (`2025` CFS: CapEx `47.52T KRW`, OCF `85.32T KRW`) and SK hynix (`2025` CFS: CapEx `27.52T KRW`, OCF `53.37T KRW`).
  - Updated `parse_edinet()` to extract multi-metric Kioxia (`E35948`) IFRS tags (`Capex (overview)` labeled `basis="overview_accrual"`) and verified live against `S100W440` (FY24/25) and `S100YJ18` (FY25/26).
  - Updated `scripts/refresh_disclosures.py` with `build_keyed_coverage()` so configured SEC/DART/EDINET sources report explicit `in_context_store` / `configured_pending_context` statuses without wiping `data/disclosures/active.json`.
- **Performance, UX & Bundle Hardening (M4):**
  - Restored `frontend/node_modules/flag-icons` via `npm ci`; verified **`278`** bundled 4×3 SVG flags in `frontend/dist/assets/flags/` with 0 zero-byte files.
  - Replaced naive API caches with thread-safe `_BoundedLRUCache(maxsize=64)` and consolidated 7 filtered DuckDB scans in `api_overview_history` into a temp table (`filtered_panel`), cutting cold `all_routes` latency from `28.3s` to **`23.3s` (-17.6%)**.
  - Replaced `Globe3D.tsx` unconditional `requestAnimationFrame` loop with event-driven rendering (`requestRenderRef` / `visibilitychange`).
  - Added compact `data-overview-date-range` badge in `OverviewPage.tsx` and cleared loading state on fetch error.
  - Hardened `scripts/prepare_cloud_run_bundle.py` with `0755`/`0644` permission normalization, kept `data/asia/` excluded, and fixed the `src/memory_intel/backups/` false-positive guard.
- **Browser QA & Bug Fix (M5):**
  - Fixed genuine source-attribution defect in `frontend/src/pages/IndustryPage.tsx:346` where World Bank annual proxy cards were hardcoded as `FRED · WB_...` with raw ISO microsecond timestamps; now renders `World Bank · WB_... · YYYY-MM-DD` (rebuilt & re-verified in Chrome).
  - Real-data Chrome QA across all **9 routes × EN & ZH-CN** at `1440×900` plus responsive spot-checks (`1024×768`, `768×1024`, `390×844`): **0** `pageerror`, **0** `console.error`, **0** HTTP ≥400, **0 px** horizontal overflow, **5/5** `Globe3D` SVG flags HTTP 200, valid CSV (`15.8 MB`) and JSON (`73.4 MB`) exports.

## Active Data & Verification

- **Active snapshot:** `snap_20261229_035338_be305b` (`REAL_PARTIAL`, `is_synthetic: false`).
- **Active context vintage:** **`v20261229_220916`** (`14` series, `20` policy, `89` raw / `120` merged financials, `unavailable: []`).
- **Python regression suite:** `/home/antigravity/.venv/bin/pytest -q --tb=short` → **`326 passed, 1 warning in 153.65s`** (Starlette `httpx`/`httpx2` deprecation warning only).
- **Frontend build:** `npx tsc --noEmit` exit `0`, `npm run build` exit `0`; `278` bundled SVG flags; main JS chunk `1,470.65 kB → 1,032.14 kB` (`index-Db6aZ0K2.js`).
- **Parallel Verification Wave:** **PASS** — `reviewer_1` APPROVE, `reviewer_2` APPROVE, `challenger_1` APPROVE, `auditor_1` CLEAN.
- **Playwright suite:** `PW_CHANNEL=chrome npx playwright test` → `7 passed, 7 failed` (all 7 failures are synthetic-fixture assertions against live `REAL_PARTIAL` data).
- **Blocked sources preserved:** `trade_cn_gacc`, `qual_x_api_v2`, `prices_public_references` (all `status: blocked`, `retirement_status: blocked`, `decision_status: denied`).
- **Live Cloud Run Deployment:**
  - Service: `memory-intel-dashboard` (`asia-southeast1`, project `avian-lacing-ptpdm`)
  - URL: `https://memory-intel-dashboard-1072959718789.asia-southeast1.run.app`
  - Prior rollback revisions kept intact: `memory-intel-dashboard-00028-xdz`, `memory-intel-dashboard-00030-jr7`
  - Active revision: **`memory-intel-dashboard-00031-m62`** (`ACTIVE: yes`, 100% traffic, deployed `2026-12-30 17:35:55 UTC`)
  - Live HTTP smoke tests (7/7 PASS): `/` 200 (`index-Db6aZ0K2.js`), `/api/health` 200 (`status=ok`, `snap_20261229_035338_be305b`, `is_synthetic=False`), `/api/overview` 200 (`3.3 MB`), `/api/briefing/html?snapshot_id=../../etc/passwd` **400**, `/api/briefing/html?snapshot_id=nonexistent_snap` **404**, `/api/operator/quarantine?page=1&page_size=5` **200** (`3.1 KB`, `total=6437`, `validation_issues=5`), `/assets/flags/us-C73uVeEr.svg` **200** (`Cache-Control: public, max-age=31536000, immutable`).

## Remaining Gaps, Follow-ups & External Dependencies

1. **Gate 1 approval (`config/app.yaml`):** Needed before bulk US Census HS10 or Japan e-Stat HS9 historical ingestion (`gate_1_approved: false`, `live_ingestion_enabled: false`).
2. **Non-blocking code hardening follow-ups (from verification wave):**
   - Secondary param `.strip()` / consistent casing in `/api/trade/history` (`product_group`, `valuation_basis`, `matrix_reporters`, `sm_reporters`).
   - Reject `..` / path separators in `GLEIFLeiAdapter.build_request()` and `CBSStatLineAdapter.build_request()`.
   - Guard `mirror_audit._safe_float()` with `math.isfinite()`.
   - Minor `E402` lint cleanup in `tests/test_api_fixes_and_perf.py:18-20`.
   - `batch_bytes` UTF-8 byte length accuracy in streaming JSON export.
3. **ZH-CN glossary approval:** Review draft translations and add missing `LABELS_ZH` entries for 10 World Bank titles.
4. **`USITC_DATAWEB_API_KEY` rotation:** Expires **`2027-01-12`**.
5. **UN Comtrade preview redistribution:** Written UNSD permission required before distributing `data/asia/` previews on Cloud Run or public GitHub.
6. **External/resident restrictions:** Korea `data.go.kr` requires Korean account/identity verification; China Customs, X API v2, and commercial pricing (TrendForce/DRAMeXchange) remain blocked; Taiwan OGDL/SIA/WSTS remain isolated from customs totals.
7. **Data caveats:** Sandisk FY2023–FY2025 carve-out rows overlap WDC pre-spin-off intervals (never sum); World Bank lacks `TWN` and `CHN` `NV.IND.MANF.KD.ZG`; Japan e-Stat 2026 tables remain preliminary; CXMT/YMTC remain unquantified.
8. **Physical Windows 10/11 launcher verification:** Not yet run on a real Windows machine.

## References

- [Active checklist](docs/15_active_work_checklist.md)
- [Measurement rules & verified schemas](docs/14_measurement_and_coverage.md)
- [Completion & gap audit](docs/13_completion_and_research_gap_audit.md)
- [Source catalogue & API priorities](docs/14_additional_country_verification_apis.md)
- [Setup & synthetic demo](README.md)
