# Global Memory Industry Intelligence System · 29 December 2026

Active branch: `feat/full-orca-sync-20261229` (base `afa3829`, 22 commits ahead of `origin/main` `9ce771d`; working tree holds verified M2–M6a edits pending independent verification and release). Gate 1 remains closed (`gate_1_approved: false`, `live_ingestion_enabled: false`).

## Completed Work (M1–M6a)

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
- **Python regression suite (M6a):** `/home/antigravity/.venv/bin/python -m pytest -q` → **`297 passed, 1 warning in 128.01s (0:02:08)`** (Starlette `httpx`/`httpx2` deprecation warning only).
- **Frontend build:** `npm run build` (`tsc --noEmit && vite build`) exited `0`; `278` bundled SVG flags.
- **Playwright suite:** `PW_CHANNEL=chrome npx playwright test` → `7 passed, 7 failed` (all 7 failures are synthetic-fixture assertions against live `REAL_PARTIAL` data).
- **Blocked sources preserved:** `trade_cn_gacc`, `qual_x_api_v2`, `prices_public_references` (all `status: blocked`, `retirement_status: blocked`, `decision_status: denied`).

## Remaining Gaps & External Dependencies

1. **Gate 1 approval (`config/app.yaml`):** Needed before bulk US Census HS10 or Japan e-Stat HS9 historical ingestion (`gate_1_approved: false`, `live_ingestion_enabled: false`).
2. **EDINET Kioxia auto-lookup:** `JP_EDINET_DOCUMENT_ID` is not set in `.env`; add auto-lookup (or set `S100YJ18`) and verify cash-flow PP&E CapEx tag vs `Capex (overview)`.
3. **`USITC_DATAWEB_API_KEY` rotation:** Expires **`2027-01-12`**.
4. **UN Comtrade preview redistribution:** Written UNSD permission required before distributing `data/asia/` previews on Cloud Run or public GitHub.
5. **Cloud Run authentication:** `gcloud auth list` shows `No credentialed accounts` and `GOOGLE_APPLICATION_CREDENTIALS` is unset; authentication is required before deploying the verified build/data bundle.
6. **External/resident restrictions:** Korea `data.go.kr` requires Korean account/identity verification; China Customs, X API v2, and commercial pricing (TrendForce/DRAMeXchange) remain blocked; Taiwan OGDL/SIA/WSTS remain isolated from customs totals.
7. **Data caveats:** Sandisk FY2023–FY2025 carve-out rows overlap WDC pre-spin-off intervals (never sum); World Bank lacks `TWN` and `CHN` `NV.IND.MANF.KD.ZG`; Japan e-Stat 2026 tables remain preliminary; CXMT/YMTC remain unquantified; 10 World Bank titles lack `LABELS_ZH` entries.
8. **Git sync & release:** Local `main` is behind `origin/main` by 35 commits (`c7d0cba` vs `9ce771d`); `feat/full-orca-sync-20261229` is 22 commits ahead / 0 behind `origin/main`. Sync cleanly during the release step after independent verification.
9. **Physical Windows 10/11 launcher verification:** Not yet run on a real Windows machine.

## References

- [Active checklist](docs/15_active_work_checklist.md)
- [Measurement rules & verified schemas](docs/14_measurement_and_coverage.md)
- [Completion & gap audit](docs/13_completion_and_research_gap_audit.md)
- [Source catalogue & API priorities](docs/14_additional_country_verification_apis.md)
- [Setup & synthetic demo](README.md)
