# 13 — Original Plan Completion Checklist & Memory Industry Researcher Gap Audit

**Repository:** `sophicas/memory-research` (`feat/full-orca-sync-20261229`)  
**Date:** 2026-12-29  
**Purpose:** Honest, item-by-item checklist against the original project plan (`memory-industry-intelligence-instruction.md`), plus an independent memory-industry researcher assessment of whether the current datasets are enough and what legal/official keyless or non-API sources should be added next.

---

## Status Legend
- **DONE** — Built, tested, and verified directly in code/data/live UI.
- **PARTIAL** — Core implementation or subset of data is working; key scope/coverage/sign-off items remain.
- **NOT STARTED** — Catalogued or planned, not yet implemented/ingested.
- **BLOCKED** — Blocked by missing API keys, paid licenses, written vendor permission, or anti-bot/ToS restrictions.

---

## 1. Original Plan Completion Checklist

### Governance, Schemas & Source Catalog
| Item | Status | Evidence / Notes |
|---|---|---|
| Repo foundation, CI, secret scanner | **DONE** | Phase 0 merged; `ruff` clean; `.env` and `data/` gitignored. |
| Canonical 36-field observation schema & 17 statuses | **DONE** | `schemas/observation.schema.json`, `docs/03_data_dictionary.md`. |
| Source catalogue (36 sources + 16-item rights checklist) | **DONE** | `config/sources/` validated by `tests/test_configs.py`. |
| Gate 1 maintainer sign-off (`config/app.yaml`) | **PARTIAL** | Guardrails implemented; default `gate_1_approved: false`, `live_ingestion_enabled: false` awaiting explicit human sign-off. |
| EN / ZH-CN glossary | **PARTIAL** | Draft glossary in `docs/glossary_en_zh.yaml`; UI translation mostly complete; final human glossary approval pending. |
| Rejected / blocked sources governance log | **DONE** | `docs/07_rejected_sources_log.md` (`trade_cn_gacc`, `qual_x_api_v2`, `DRAMeXchange`, `Moneyrecipe`). |

### Trade Data Coverage (Global Bilateral & Historical)
| Item | Status | Evidence / Notes |
|---|---|---|
| Active promoted snapshot (`REAL_PARTIAL`) | **DONE** | `snap_20261229_035338_be305b`: 29 reporters (EU-27 + SG + HK World totals), `30,787` rows, `2026-07`–`2026-10`, `0` quarantined. |
| Eurostat Comext long history (`2017-01`–`2026-10`) | **DONE** | Local `data/history/v20261228_224350`: `800,747` rows, all 27 EU reporters, `missing: []`. |
| UN Comtrade public preview (`2017-01`–`2026-10`, local-only) | **PARTIAL** | `v20261229_092251` confirmed **887** available reporter-months (`USA`, `JPN`, `MYS`, `HKG`, `THA`, `SGP`, `KOR`, `VNM`) starting `2017-01`. Local preview verified with 118 US, 108 KR and 118 JP months on 2026-12-30. Additional downloads remain local. Excluded from Cloud Run redistribution pending written UNSD permission. |
| Direct US Census bilateral reporter (`HS10`) | **PARTIAL (PREFLIGHTED)** | `US_CENSUS_API_KEY` saved (19 total keys in gitignored `.env` / GitHub Actions secrets). Period `2026-10` HS10 preflight passed 4/4 HTTP 200 (`854232*`: 9 import / 6 export HS10 codes; `852351*`: 1 code). Bulk pull awaits Gate 1 approval. USITC DataWeb (`/dataweb/api/v2/`) also verified HTTP 200 (`USITC_DATAWEB_API_KEY` expires `2027-01-12`). |
| Direct Korea Customs bilateral reporter (`HSK10`) | **BLOCKED** | `DATA_GO_KR_SERVICE_KEY` (`data.go.kr`) requires Korean account/identity verification and is unavailable to non-residents (replaced by UN Comtrade KOR + `tradedata.go.kr` + ECOS/KOSIS + partner mirrors). |
| Direct Japan e-Stat bilateral reporter (`HS9`) | **PARTIAL (METADATA VALIDATED)** | `JAPAN_ESTAT_APP_ID` saved (19 total keys). All 6 `getMetaInfo` tables validated live (HTTP 200, API status `0`) and saved under gitignored `data/estat_metadata/`; `monthly_plan()` passed 6/6 (+ 12/12 months on `0004049306`). Note 2026 tables remain **確報** / **確速** (preliminary Nov 2026 imports). Bulk pull awaits Gate 1 approval. |
| Direct Taiwan Customs (`CCC11`) | **PARTIAL** | OGDL v1.0 open CSVs exist, but no confirmed REST API for monthly CCC11 bilateral series. |
| China Customs (`trade_cn_gacc`) | **BLOCKED** | `config/sources/trade_cn_gacc.yaml` aligned to `status: blocked` (`retirement_status: blocked`, `decision_status: denied`). No official public API or bulk CSV download; anti-bot/session controls prohibit scraping. Use UN Comtrade China reporting as official fallback. |
| DRAM vs NAND vs HBM product breakdown | **PARTIAL** | Active snapshot/history separates HS6 `854232` (core memory ICs), `852351` (adjacent solid-state non-volatile storage, incl. SSDs), and `847330` (broad computer-parts proxy). API now exposes `product_scope_summary` to prevent silently mixing `847330` with `854232`. Eurostat CN8 detail (`data/cn8/v20261229_114117_cn`, `313,205` rows, `2022-01`–`2026-10`) is rendered separately in Overview. US Census HS10 and Japan e-Stat HS9 remain pending bulk pull. Customs codes do **not** isolate HBM separately. |

### Data Quality, Validation, Mirror Engine & Storage
| Item | Status | Evidence / Notes |
|---|---|---|
| DuckDB + Parquet storage, immutable raw store, SHA-256 manifests | **DONE** | `src/memory_intel/storage/`, `src/memory_intel/snapshots/`. |
| 21 validation rules (`VR-01`–`VR-21`) & quarantine | **DONE** | `tests/test_validation.py`; active snapshot has `0` quarantined rows. |
| Strict 8-key mirror comparison engine (`sym_pct_diff`) | **DONE** | `33,741` pairs computed; paginated `/api/mirror` + UI controls. |
| FX conversion (`CBC_TW` / `ECB`) without carry-forward | **DONE** | `0` null FX conversions in active snapshot. |
| Re-export separation & EU double-count guard | **DONE** | Re-exports excluded from headline totals by default; EU aggregate overlap guarded. |
| Backup / restore with zip-slip check & hash-chained audit log | **DONE** | `scripts/cli.py`, `tests/test_snapshots_stale.py`. |

### Context, Company Financials, Policy & Qualitative Intelligence
| Item | Status | Evidence / Notes |
|---|---|---|
| Macro indicators (FRED — 4 series + World Bank proxies) | **DONE** | Active context upgraded to `data/context/v20261229_220916.json` (`14` series = 4 FRED monthly + 10 World Bank annual proxies, `unavailable: []`; rollback `v20261229_220403.json` & `v20261229_082127.json` preserved). Note `TWN` is absent from World Bank v2 and `CHN` `NV.IND.MANF.KD.ZG` is all-null. `IndustryPage.tsx` now displays `World Bank · WB_...` with `YYYY-MM-DD` date. |
| Policy timeline (EU EUR-Lex, US BIS, NL KOOP, KR MOTIR) | **DONE** | `data/policy/p20261229_085521_604246.json` (`48` releases, `unavailable: []`); filterable by jurisdiction on `/industry`. |
| Company Master (9 global memory manufacturers) | **DONE** | `config/company/company_master.yaml`. |
| Company Financials — SEC EDGAR (Micron, WDC, Sandisk) | **DONE** | Live keyed filings in `data/context/v20261229_220916.json` (`30` Micron, `25` WDC, `24` Sandisk; `120` merged rows in `/api/context`). **Caveat:** Sandisk FY2023–FY2025 carve-out rows overlap WDC pre-spin-off intervals; never sum overlapping periods. |
| Company Financials — Korea Open DART (Samsung, SK hynix) | **DONE** | Live 2025 CFS pulled via `KR_DART_API_KEY`: `Revenue`, `Operating income`, **`Capex`** (`47.52T` / `27.52T KRW`), and **`Operating cash flow`** (`85.32T` / `53.37T KRW`). |
| Company Financials — Taiwan TWSE/MOPS (Nanya, Winbond) | **DONE** | Keyless monthly/YTD filings active. |
| Company Financials — Japan EDINET (Kioxia) | **PARTIAL (KEY SAVED)** | `JP_EDINET_API_KEY` saved (19 total keys) and verified live against Kioxia (`E35948`) FY2024/25 (`S100W440`) and FY2025/26 (`S100YJ18`). `parse_edinet()` updated for multi-metric extraction incl. `Capex (overview)`. Pending `JP_EDINET_DOCUMENT_ID` / auto-lookup before promoting into `data/context/`. |
| X / Twitter qualitative monitoring (`qual_x_api_v2`) | **BLOCKED** | Unofficial scraping prohibited; requires paid X API v2 `X_BEARER_TOKEN` + handle list. |
| Commercial pricing trackers (TrendForce / DRAMeXchange) | **BLOCKED** | Paid commercial subscription; scraping prohibited (`prices_public_references.yaml` aligned to `status: blocked`). |

### UI, Visualizations, Exports & Deployment
| Item | Status | Evidence / Notes |
|---|---|---|
| Executive Overview dashboard + McKinsey slate design | **DONE** | Clean 2-row filter card (`Product scope` + `Time frame`: `1M`, `Quarter`, `Half Year`, `1Y`, `2Y`, `3Y`, `5Y`, `All`, custom `From – To`); meta banners removed; `Latest 4M (+SG/HK)` removed so Overview uses one consistent `2017-01`–`2026-10` dataset. |
| Interactive 3D Globe | **LOCAL** | Fullscreen orthographic Canvas2D globe. Largest incoming and outgoing routes per economy by default, all partners on selection, six USD bands, island markers and hover details. See [measurement notes](14_measurement_and_coverage.md). |
| Full `2017-01`–`2026-10` Trade Explorer, Corridor Matrix & Small Multiples | **DONE** | DuckDB-cached `GET /api/overview/history` & `GET /api/trade/history` (`800,747` rows, 118 months, 27 EU reporters, 228 global partners); Corridor Matrix fixed with 6-tier ramp + country groups (`EU Core`, `East Asia`, `ASEAN`, `Central Europe`, `Global Hubs`); Small Multiples supports both EU reporter and global partner groups. |
| Actual selected date-range badges on charts | **DONE** | Displayed on Overview (Monthly Trend & Unit Values), History, and Industry (4 FRED cards). |
| Self-contained HTML briefing, CSV (UTF-8-BOM), streamed JSON export | **DONE** | `/api/exports/json` streamed in 64 KiB chunks (bypasses Cloud Run 32 MiB cap). |
| Cloud Run deployment | **DONE** | Revision **`memory-intel-dashboard-00028-xdz`** (`2194714`) at `https://memory-intel-dashboard-1072959718789.asia-southeast1.run.app`. |
| Physical Windows 10/11 launcher verification (`scripts/windows/`) | **NOT STARTED** | Scripts written and unit-tested, but not yet tested on a real Windows machine. |

---

## 2. Memory Industry Researcher Gap Assessment

> **Question:** *Are these data really enough, and is this all we need to analyze the global memory industry?*  
> **Honest answer: No.** What we have is a strong, auditable **trade-flow & filing foundation**, NOT yet a complete memory-cycle intelligence desk.

### Critical Blind Spots Right Now
1. **Product granularity (`DRAM` vs `NAND` vs `HBM`):**
   - HS6 `854232` lumps together commodity DDR4/DDR5 DRAM, HBM3E/HBM4 stacks, SLC/TLC/QLC NAND flash, NOR flash, and SRAM.
   - A 20% jump in `854232` trade could mean an HBM pricing boom, a NAND inventory dump, or a foundry packaging shift — you cannot tell them apart from HS6 alone.
2. **Bit growth vs ASP (Price × Volume separation):**
   - Customs values mix **price** and **quantity** (often reported in kg, which shrinks as lithography scales!). Memory analysts live on **bit supply growth**, **bit demand growth**, and **ASP per Gb / GB**.
3. **Contract vs Spot Prices & Inventory Days:**
   - Trade data lags 30–60 days. Cycle turning points show up first in **DRAM/NAND spot vs contract spreads**, **producer finished-goods inventory days**, and **channel/OEM inventory comments** on earnings calls.
4. **Supply-Side Capacity & CapEx Cycle:**
   - Wafer starts per month (wspm), HBM packaging (CoWoS / TSV) bottlenecks, cleanroom buildouts, and WFE CapEx intensity drive supply 4–8 quarters forward.
5. **Asian Bilateral Flows & Export Controls:**
   - Over 80% of global DRAM/NAND manufacturing happens in **South Korea, Japan, Taiwan, China, and Singapore**, with US hyperscalers and China OEMs driving demand. Without **US/KR/JP/TW/CN direct reporters**, EU-27 only captures downstream demand & distribution corridors.
6. **End-Demand Mix:**
   - Memory demand depends on **AI server/accelerator unit growth**, **enterprise vs client SSD attach rates**, **smartphone/PC average DRAM/NAND content per box**, and **automotive/industrial cycles**.

---

## 3. High-Value Legal, Official Keyless / Non-API Sources to Add Next

No scraping of protected sites or ToS bypasses is needed for any of these high-impact upgrades:

| Priority | Source | What It Unlocks | Access Method |
|---|---|---|---|
| **P0** | **Eurostat Comext CN8 (`DS-045409`, 8-digit)** | Eurostat product descriptions for 2022–2026 identify DRAM (`85423231`, `85423239`), Flash (`85423261`, `85423269`) and SRAM (`85423245`). Other memory includes suffixes 11, 19, 55, 75 and 90. Flash includes more than NAND. | Official keyless Eurostat SDMX/bulk API. Pulled locally in `v20261229_114117_cn`; excluded from HS6 totals to prevent double counting. |
| **P0** | **UN Comtrade Public Preview (`2017-01`–`2026-10`)** | Bilateral memory trade for **US, JP, KR, SG, HK, MY, TH, VN** (local research panel; completion already running) | Official keyless public API (`scripts/refresh_asia.py`) |
| **P1** | **Taiwan OGDL Open Trade CSVs (`data.gov.tw`)** | Taiwan monthly semiconductor exports incl. DRAM/Flash split (`CCC11`) | Official open CSV downloads (license: OGDL v1.0) |
| **P1** | **World Bank Pink Sheet / IMF / OECD APIs** | Global IP, semiconductor trade indices, FX, macro demand proxies | Official keyless REST/CSV APIs |
| **P1** | **FRED Keyless CSV (`fredgraph.csv`) + API** | US PPI for semiconductors/memory (`PCU334413334413`), US industrial production, computer/server orders, yields | Already connected via `FRED_API_KEY` |
| **P1** | **SEC EDGAR XBRL `companyfacts` + 10-Q/10-K earnings** | Micron & Western Digital revenue by segment (DRAM vs NAND, Cloud/Data Center vs Client), CapEx, gross margin, inventory days | Already connected via `SEC_USER_AGENT` |
| **P1** | **TWSE / MOPS Open Monthly Revenue** | Monthly revenue trend for Nanya (DRAM), Winbond (NOR/Specialty DRAM), Macronix, Phison (NAND controllers) | Official keyless public endpoints |
| **P2** | **Company Investor Relations Press Releases (Public)** | Quarterly bit shipment QoQ%, ASP QoQ%, CapEx guidance, HBM roadmap (Micron, SK hynix, Samsung, Kioxia) | Public IR RSS / downloadable PDFs (manual/official links, properly cited) |
| **P2** | **SIA / WSTS Public Headline Releases** | Monthly global semiconductor billings & regional YoY growth | Public press releases (citation metadata / headline figures) |
| **P2** | **US BIS Federal Register API** | Machine-readable export-control rule updates (entities, ECCN, HBM restrictions) | Official keyless API (already active in `data/policy/`) |
| **P2** | **SEMI / Equipment OEM Filings (ASML, Lam, AMAT, TEL)** | Leading WFE CapEx & memory-segment equipment bookings (2–4Q lead indicator) | SEC EDGAR XBRL / public IR releases |

> **Credential & access status (19 keys saved in gitignored `.env` / GitHub Actions secrets):** `US_CENSUS_API_KEY`, `USITC_DATAWEB_API_KEY` (expires `2027-01-12`), `JAPAN_ESTAT_APP_ID`, `JP_EDINET_API_KEY`, `KR_DART_API_KEY`, `FRED_API_KEY`, and `SEC_USER_AGENT` are already saved and live-verified. What remains blocked/unavailable externally: Korea `data.go.kr` (`DATA_GO_KR_SERVICE_KEY` requires Korean resident/identity verification), China Customs (`trade_cn_gacc`, no official API), commercial spot/contract pricing (`prices_public_references` / TrendForce / DRAMeXchange), and official X API v2 (`X_BEARER_TOKEN`).
