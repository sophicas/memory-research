# Active Work Checklist

Updated 2026-12-30. This checklist tracks the current local worktree. It does not authorize Gate 1, Cloud Run deployment or redistribution of local UN Comtrade previews.

## Current interaction work

- [x] Keep the globe as the primary map with dark space backdrop.
- [x] Keep hover details for a corridor line.
- [x] Click a corridor line to pin a corridor breakdown panel.
- [x] Show both directions when a reciprocal route exists.
- [x] Show reported value, export/import shares, coverage months and exporter/mirror amounts.
- [x] Close the pinned corridor panel without changing country selection.
- [x] Preserve country click selection and line inspection behavior.
- [x] Verify at 1440x900 with the browser suite.

## Corridor research tools

- [x] Add a compact monthly corridor trend chart inside the pinned panel.
- [x] Add product-scope rows to the pinned panel when multiple HS6 scopes are selected.
- [x] Add a mirror-balance indicator with an explicit unavailable state.
- [x] Add a route export action for the selected corridor, preserving provenance and date range. Disabled for local preview data.
- [x] Switch economy perspective with exports above zero, imports below and net exports in white. Hide the net when matching coverage is missing.
- [x] Reconcile 2025-11 through 2026-10 CHN–USA HS854232 with the local monthly rows. Both directions have 12 months.
- [x] Check apparent drops against consistent reporting coverage. The early 2024 trough is absent in the current local series. From December 2025 to January 2026, the 29 continuous reporters rose from $7.68B to $7.75B while Korea coverage ended.
- [x] Show reporting changes in the Overview tooltip. Verified January 2026 at 1440×900. KR lost a series and CY and MT added series.
- [x] Compare with the preceding equal-length period only for matching month, HS6, direction and exporter or import-fill coverage. Verified CHN–USA for November 2025 through October 2026. KOR–CHN has insufficient coverage for this window.

## Chart and globe controls

- [x] Use the same controls across Overview, Trade, Briefing, Industry and History charts. Keep local chart windows independent from the page totals.
- [x] Toggle series, change line/bar presentation, enlarge, reset and select actual date endpoints within the loaded range.
- [x] Filter rankings, matrix axes, composition, CN8 categories, indicators and company peers. Keep CN8 shares based on all declarations.
- [x] Use the newest available company disclosure per peer for the selected basis.
- [x] Show small markers for hard-to-select economies. Show a larger ring for any selected economy. Verified on localhost with Hong Kong, Macao and Singapore visible by default and Korea appearing only when selected.

## Globe and monthly product inspection

- [x] Draw a local flag when selecting a dot and remove it on deselection. Clicked Singapore twice and checked both states. Checked nearby Hong Kong and Macao flags together at 10×.
- [x] Extend zoom to 10× and keep Flows off during country selection and camera movement. Verified that the overlay has no painted pixels when disabled.
- [x] Filter displayed directions by minimum USD value, two-way coverage, mutual leadership, partner dependence or source of the declaration. Pinned panels retain the opposite direction for context.
- [x] Inspect the chosen month's HS6 product values in both directions, with a full-period option. Pin a month using the chart or dropdown.
- [x] Show EU CN8 memory detail only for matching Comext declarations. Checked Germany–US for October 2025 and verified the detail disappears for October 2019.
- [x] Collapse filters in small fullscreen views. At 844×390 the globe now has 342 pixels of height.

## Data integration queue

- [ ] US Census HS10 bulk pull — **preflighted** (4/4 HTTP 200 on `2026-10`; `854232*` has 9 import / 6 export HS10 codes; `852351*` has 1 code; USITC DataWeb `/dataweb/api/v2/` 3/3 valid paths HTTP 200). Bulk pull awaits approved rights, Gate 1 (`config/app.yaml`), and detailed code mapping.
- [ ] Rotate `USITC_DATAWEB_API_KEY` before **`2027-01-12`**.
- [x] Identify six Japanese commodity tables and test year, month measure and HS9 selection offline. See [source IDs and metadata requirements](14_measurement_and_coverage.md#japan-commodity-by-country-tables).
- [x] Validate actual Japanese `getMetaInfo` dimensions across all 6 tables (HTTP 200 / API status `0`, saved under gitignored `data/estat_metadata/`, `monthly_plan()` 6/6 + 12/12 months on `0004049306`).
- [ ] Bulk Japan e-Stat HS9 pull & reconciliation — awaits source rights review and Gate 1 approval. Note 2026 tables remain **確報** / **確速** (preliminary Nov 2026 imports).
- [x] Refresh World Bank annual proxies into `data/context/v20261229_220916.json` (`14` series = 4 FRED monthly + 10 World Bank annual, `20` policy, `89` financials, `unavailable: []`; rollback `v20261229_220403.json` & `v20261229_082127.json` preserved). Note `TWN` is absent from World Bank v2 and `CHN` `NV.IND.MANF.KD.ZG` is all-null.
- [x] Extract Samsung Electronics & SK hynix 2025 CFS `Capex` (`47.52T` / `27.52T KRW`) and `Operating cash flow` (`85.32T` / `53.37T KRW`) via Open DART (`filings.py:parse_dart()`).
- [x] Fix SingStat HS6/HS8 strict-prefix double-counting in `resolve_disjoint_rows()`, add `product_scope_summary` separation for `854232` / `852351` / `847330`, and align `config/sources/trade_cn_gacc.yaml` to `status: blocked`.
- [x] Preflight ECB FX (`EXR/M.USD.EUR.SP00.A`): `119/119` months (`2017-01`–`2026-11`, `missing: []`).
- [x] Wire EDINET Kioxia (`E35948`) auto-lookup (`find_latest_edinet_doc()` with cash-flow PP&E CapEx fallback in `src/memory_intel/orchestration/filings.py`).
- [x] Register 8 keyless candidate adapters in `src/memory_intel/ingestion/adapters/context_keyless.py` (all failing closed under Gate 1), add `config/supply_chain/fab_clusters.yaml` (16 clusters, structural linkage only), and add `mirror-audit` CLI subcommand in `src/memory_intel/reporting/mirror_audit.py`.
- [x] Reconcile `docs/10_acceptance_checklist.md` and `config/modules/deferred_modules.yaml` with current implementation status.
- [ ] Obtain written UNSD permission before redistributing UN Comtrade public preview datasets (`data/asia/`) on Cloud Run or public GitHub.
- [x] Cloud Run Starter Tier deployment auth is live via `auth/access_token_file` (project `avian-lacing-ptpdm`, region `asia-southeast1`, service `memory-intel-dashboard`).
- [ ] Keep Korea `data.go.kr` (non-resident verification constraint), China Customs (`trade_cn_gacc`), X API (`qual_x_api_v2`), and `prices_public_references` (DRAMeXchange) blocked under the rights log.
- [ ] Keep Taiwan OGDL, SIA and WSTS information isolated from numeric customs totals.

## Readability review and cleanup

- [x] Remove duplicate chart date badges that continued displaying the full period after changing chart dates.
- [x] Replace empty status counts with trade coverage shares. Keep actual validation warnings visible.
- [x] Move industry reference links after the analysis and put proposed research views behind a disclosure.
- [x] Remove unused mapping packages and consolidate browser-test configuration.
- [x] Include the upstream source catalog and check candidate status separately from active ingestion.
- [x] Fix `IndustryPage.tsx` World Bank source attribution (`World Bank · WB_...` instead of hardcoded `FRED · ...`) and trim timestamps to `YYYY-MM-DD`.
- [x] Restore `flag-icons` (`278` bundled SVGs), replace `Globe3D.tsx` unconditional RAF loop with event-driven rendering, add `data-overview-date-range` badge in `OverviewPage.tsx`, and harden `scripts/prepare_cloud_run_bundle.py` permissions (`0755`/`0644`).
- [x] Backend bug fixes & perf: B1 (`500→400`), B2 (`200→404`), B6 (structured `/api/context` unavailable entries), B8 (thread-safe `SnapshotReader` lock+gen), B10 (normalized cache keys), O3 (true streaming JSON export), O5 (`_overview_cache` reuse on `/api/briefing`), O6 (optional pagination on `/api/operator/quarantine`), O7 (immutable flag SVG caching), O8 (single-pass DuckDB facets).
- [x] Frontend bug fixes & perf: B3 (bilingual `ErrorBoundary`), B4/B5 (`OperatorPage` fetch errors + poll churn fix), B7 (`exitFullscreen` guard), B9 (cancellation guards on Briefing/Mirror/Evidence), B11 (env-neutral footer), O1 (`echarts/core` tree-shaking dropping main JS chunk `1,470.65 kB → 1,032.14 kB`, `-29.8%` raw / `-29.4%` gzip), O2 (canvas instance reuse), O9 (`Globe3D` `featureByCode` Map).
- [x] Fix root-anchored `.gcloudignore` and skip `node_modules` in `scripts/prepare_cloud_run_bundle.py` so `src/memory_intel/backups/` is preserved in Cloud Run bundles.
- [x] Fix live Cloud Run OOM (`SIGKILL` / signal 9 on `/api/overview/history`): add manifest-only `load_banner_meta()` & in-place `_read_parquet_rows()` in `snapshot_reader.py`, remove eager startup `app_warm_thread`, switch `/api/health` + `/api/overview/history` + `/api/trade/history` to `load_banner_meta()`, tighten `_overview_history_cache`/`_trade_history_cache` `maxsize` to `16`, and constrain DuckDB in `HistoryPanel._build()` (`threads=2, memory_limit="512MB"`). Cold peak RSS dropped `45%–85%` (max `713.3 MB` vs `1,506.0 MB` prior).

## Verification queue

- [x] Frontend production build (`npx tsc --noEmit` exit `0`, `npm run build` exit `0`, `278` flag SVGs bundled, main chunk `index-Db6aZ0K2.js`).
- [x] Python test suite (`/home/antigravity/.venv/bin/pytest -q --tb=short`): **`326 passed, 1 warning in 153.65s`** prior to OOM fix; post-fix targeted suite (`test_api.py`, `test_api_fixes_and_perf.py`, `test_security*.py`, `test_history*.py`): **`46 passed`** (includes 4 new OOM regression tests).
- [x] Live Cloud Run revision **`memory-intel-dashboard-00032-8mm`** (`--memory=2Gi --concurrency=20`, 100% traffic; rollback revisions `00028-xdz`, `00030-jr7`, `00031-m62` intact): **11/11** live endpoint checks passed (including bare & compact `/api/overview/history` HTTP 200, `/api/exports/csv` path traversal **400** / missing **404**, flag SVG **200** `immutable`); **0** `Out-of-memory`, **0** `signal 9`, **0** HTTP `>=500` events in Cloud Run logs.
- [x] Parallel Verification Wave passed (`reviewer_1` APPROVE, `reviewer_2` APPROVE, `challenger_1` APPROVE, `auditor_1` CLEAN).
- [x] Chrome real-data QA across all 9 routes (EN & ZH-CN) at `1440×900` plus responsive spot-checks (`1024×768`, `768×1024`, `390×844`): 0 `pageerror`, 0 `console.error`, 0 HTTP ≥400, 0 px overflow, 5/5 `Globe3D` flags HTTP 200.
- [ ] Physical Windows 10/11 launcher verification (`scripts/windows/`).
- [ ] Update synthetic-fixture expectations in `frontend/e2e/dashboard.spec.ts` or run isolated with `PW_LOCAL=1` (`7 passed, 7 failed` only due to `REAL_PARTIAL` vs synthetic assertions).
- [ ] Non-blocking follow-ups from verification wave: secondary param `.strip()`/casing in `/api/trade/history`, `..` path guard in `GLEIFLeiAdapter`/`CBSStatLineAdapter`, `math.isfinite()` guard in `mirror_audit._safe_float()`, minor `E402` lint cleanup in `tests/test_api_fixes_and_perf.py:18-20`, `batch_bytes` UTF-8 len, ZH-CN glossary approval, and Gate 1 maintainer sign-off.
