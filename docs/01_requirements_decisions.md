# 01 — Requirements, Conflict Resolutions & Locked Decisions

**Version:** `0.1.0`  
**Status:** Locked (Gate 0 baseline)  
**Sole Approver:** Repository Maintainer  
**Effective Date:** 2026-12-27

This document records the authoritative requirements, resolved design contradictions (**C1–C11**), locked project decisions (**Q1–Q27**), and finalized `/grill-me` refinements (**Rounds 1–3**) for the **Global Memory Industry Intelligence System** (`sophicas/memory-research`).

> **Scope & Terms Notice:** This project is scoped strictly as **personal, non-commercial research only**. Independently, **every external data source's own terms of service and licensing clauses remain controlling** and must be logged per source in `config/sources/*.yaml` and `docs/06_rights_decision_log.md` before Gate 1 approval — especially clauses defining internal-business, research, or commodities-trading use.

---

## 1. Governance & Approval Model

| Role | Authority |
|---|---|
| **Maintainer** | **Sole approver** for all phase gates (**Gate 0**, **Gate 1**, **Gate 2**, **Gate 3 / V1 acceptance**), source rights clearances, `docs/glossary_en_zh.yaml` approval, named X expert handles, paid data-tier approvals (if ever proposed), and release promotions. |
| **External Publication** | **Not permitted.** All views and briefings are local/internal research artifacts only. |
| **Live Data Gate (Gate 1)** | Zero live trade, X, or RSS API calls or real-data ingestion occur before explicit maintainer sign-off at Gate 1. |
| **Paid Sources** | Zero paid sources, cloud hosting, hosted maps, or commercial reports are assumed or committed without explicit maintainer approval. |

---

## 2. Resolved Contradictions (C1–C11)

| # | Contradiction / Tension | Resolution |
|---|---|---|
| **C1** | Local backups vs. no backup planned vs. mandatory restore test | Local zip backups **are required**: automatic zip archive created before each snapshot promotion plus manual CLI command (`python scripts/cli.py backup`), retaining the **last 5 archives** in `backups/` outside `data/`. A backup is considered valid only after a restore test passes. (Q1, Round 3) |
| **C2** | Current snapshot only vs. retaining prior vintages & rollback | Retain `current` + `last_good` + prior permitted vintages, up to the **last 12 snapshots** (configurable), alongside **24 months** of raw permitted files (subject to strictest licence) and a **10 GB** disk warning cap. (Q2, Q16) |
| **C3** | Personal/non-commercial vs. trading-firm / boss language | Project usage is classified as **personal, non-commercial research only**. Each source's own licence terms remain independently controlling and are recorded separately (flagging internal-business/trading clauses). (Q3) |
| **C4** | Boss delivery channel (offline file vs. localhost vs. hosted link) | V1 delivery uses **both** self-contained offline exported HTML briefings and live localhost demo on the maintainer's PC (`http://127.0.0.1:8000`). Hosted web-app links are deferred post-V1. (Q5) |
| **C5** | Desktop-only vs. 1440/1024/768/390 viewport testing gate | **Desktop-first**, polished at `1440px` and `1024px`, with a clean readable fallback layout at `768px` and `390px`. (Q18) |
| **C6** | Small pilot vs. all countries & longest history | **Skip the formal small pilot**; target all available reporters and `2017+` history. Adapters still execute bounded smoke tests, strict pagination, and rate-limit guards before full pulls. (Q6, Q11) |
| **C7** | Zero credentials vs. official APIs requiring free keys | Allow free registered API keys stored locally in a plain gitignored `.env` file (with `.env.example` template only). Sources requiring missing keys stay marked `blocked` until provided. No OS Credential Manager popups. (Q9, Round 3) |
| **C8** | Broad `HS 854232` vs. DRAM/NAND/HBM split expectations | Start with **`HS 854232`** baseline (explicitly acknowledging it combines DRAM, Flash/NAND, and other memory ICs; HBM is rarely separated even nationally). Keep **`HS 852351` (SSD)** strictly separate. Design the taxonomy schema for defensible national 8/10-digit splits (HSK, CCC, HTS10, CN8, Japan stat codes, China GACC 8-digit). (Q7) |
| **C9** | Ambiguous governance roles ("maintainer" / "owner" / "boss") | **Maintainer** is the sole approver for all gates, sign-offs, and V1 acceptance. (Q4) |
| **C10** | Unspecified frontend stack, financial conventions, and thresholds | Frontend locked to **React + Vite + TypeScript + Tailwind CSS v4 + Radix UI/shadcn-style + Lucide + TanStack Table + Apache ECharts**, with compiled `frontend/dist/` committed to Git and served by FastAPI on `127.0.0.1:8000`. Financial conventions and calibrated triggers locked in `docs/04_formula_catalog.md` and `docs/05_validation_spec.md`. (Q12–Q14, Q17, Round 2) |
| **C11** | Repository boundary & OS mismatch (Linux dev vs. Windows runtime) | Never copy controlling instruction `.md` or local skill into `sophicas/memory-research`. Commit working engineering docs (`docs/01_`–`12_`, schemas, YAML catalogues, glossary). Target **Windows 10/11** (`py -3.12`, `run.bat` + `start.ps1`). (Q23, Q25) |

---

## 3. Locked Project Decisions (Q1–Q27)

### A. Contradictions & Governance
- **Q1:** Include a local zip backup script + restore test for `data/` and `audit/`.
- **Q2:** Retain `current` + `last_good` + prior permitted vintages, with configurable limit.
- **Q3:** Treat project usage as personal, non-commercial research only, while recording each source's own terms independently.
- **Q4:** Maintainer is the sole approver for all gates including V1 acceptance.
- **Q5:** V1 delivery uses both offline exported HTML briefing and live localhost demo; hosted web-app access is deferred post-V1.

### B. Real-Data Scope, Sources & Licensing
- **Q6 (No-Pilot Smoke-Test Strategy):** Skip a restricted formal pilot; target all available reporters and full history immediately after Gate 1. Each adapter still runs bounded smoke tests, strict pagination, and rate-limit guards before executing full historical pulls.
- **Q7:** Start with `HS 854232`; design schema for national 8/10-digit DRAM/NAND extensions and strictly separate SSD **`HS 852351`**.
- **Q8:** Catalogue all relevant source modules (official customs/stats, FX, filings, prices, macro, policy) plus qualitative/expert commentary strictly isolated in the `qualitative_lead` tier (tagged `INTERPRETATION` / `UNVERIFIED_LEAD`, never mixed into quantitative trade observations, subject to ToS/rights review before any automation).
- **Q9:** Allow free API keys stored locally in gitignored `.env`; mark sources `blocked` until provided.
- **Q10:** Build and test end-to-end with **synthetic fixtures** first; execute live pulls only after Gate 1 rights sign-off.
- **Q11 (2017+ / HS 2022 Baseline):** Target historical depth **`2017+`**. Flag **`2022+`** as the **HS 2022 comparable baseline**; retain **`2017–2021`** as a separate pre-break series (never silently concatenated into comparable rankings).

### C. Data Conventions & Quality Thresholds
- **Q12:** USD base currency: source-provided USD first, derived USD via ECB/BIS period-average FX fallback where needed, always preserving native currency alongside.
- **Q13:** Nominal USD, positive exports/imports (`net = X - M`); rounding: USD 0 decimals / `$M` 1 decimal / `%` 1 decimal / HHI integer.
- **Q14:** Configurable review triggers: `>= 5%` annual-vs-complete-months, `>= 10%` mirror discrepancy, `>= 50%` MoM / `>= 100%` YoY on values `>= $1M`, `> 15 days` past expected release lag = `stale`.
- **Q15:** Exclude re-exports from headline direct exports by default; expose separately with an opt-in toggle.
- **Q16:** Retention caps: **24 months** raw (per strictest licence), **last 12 snapshots**, **10 GB** disk warning cap.

### D. UI, Language & Briefing Experience
- **Q17:** React + Vite + TypeScript + Apache ECharts compiled to static `frontend/dist/` and served by FastAPI on `127.0.0.1:8000` (Python-only Windows runtime; Node.js needed only for UI rebuilds).
- **Q18:** Desktop-first polished at `1440px` and `1024px`; clean readable fallback at `768px` and `390px`.
- **Q19:** English UI first with full i18n scaffolding and a full draft EN ↔ ZH-CN glossary (`docs/glossary_en_zh.yaml`); enable live ZH-CN UI toggle after maintainer approves terms.
- **Q20:** Natural Earth **`1:50m`** (~5 MB local public-domain GeoJSON) keeping HK/MO/TW/SG explicit, with table fallback for small economies.
- **Q21:** Restrained institutional palette (dark slate executive canvas, light analytical tables/drawer, warm paper briefing, semantic CSS design tokens).
- **Q22:** Local bookmarks and observation-linked research notes (`data/notes/`) are deferred to **V1.1**.

### E. Repository, Workflow & Windows Operations
- **Q23:** Commit working engineering docs (`docs/01_`–`12_`, schemas, YAML catalogues, glossary) to `sophicas/memory-research`. Do not copy the controlling `.md` specification or local project skill into the repo.
- **Q24:** PR per phase + lightweight GitHub Actions `pytest` CI on push and pull request.
- **Q25:** Target Windows 10/11 (`py -3.12`, `scripts/windows/run.bat` + `start.ps1`), with UTF-8-BOM CSV export option for Excel compatibility.
- **Q26:** Manual UI button + CLI refresh in V1; Windows Task Scheduler automation deferred to V1.1.
- **Q27:** Environment configuration PR #1 merged (`main` at `18240b0`); Phase 0 launched on branch `phase-0-foundation`.

---

## 4. `/grill-me` Finalized Decisions (Rounds 1–3)

### Round 1 — Data & Sources
| Topic | Decision |
|---|---|
| **Overlapping sources tie-breaker** | Rank strictly by **publication recency first** (newest vintage wins), then **authority tier**. Keep all alternative sources side-by-side and inspectable, badge mixed-source views, and provide a one-click single-source filter. |
| **Combined / unspecified-regime reporters** | Include in rankings with a visible badge (`"Includes re-exports / unspecified regime"`) while keeping explicitly reported re-exports separate. |
| **Default landing period (`/`)** | Latest **complete monthly period** across top reporters (showing coverage %), with a one-click toggle to latest complete annual period. |
| **X & qualitative ingestion** | Build official X API v2 + RSS adapters (test-ready with offline mocked tests; subject to Round 2 cost/access gate). |
| **Phase 1 catalogue breadth** | Catalogue metadata for **all modules** (trade, FX, filings, prices, macro, policy, qualitative) as documentation in Phase 1. Build code adapters in later phases only for V1 trade, FX, RSS, and X. |
| **Qualitative seed list** | Seed reputable public institutions/newsletters only. Leave **named X expert handles strictly blank** for maintainer to fill in and approve. |

### Round 2 — Architecture, UI & Edge Cases
| Topic | Decision |
|---|---|
| **Source tie-breaker rule** | Strictly recency first, then authority tier; alternatives remain side-by-side. |
| **X API cost & access gate** | X API v2 stays marked **`blocked`** until maintainer approves a paid tier and supplies `X_BEARER_TOKEN` in `.env`. Free RSS runs only after Gate 1. |
| **Compiled `frontend/dist/`** | **Commit `frontend/dist/` to Git** so Windows runtime requires Python only. |
| **UI styling & components** | Tailwind CSS v4 + custom semantic CSS tokens + Radix UI/shadcn-style accessible primitives + Lucide icons + TanStack Table + Apache ECharts. |
| **Mirror CIF/FOB & non-mappable entities** | Pure unadjusted FOB-vs-CIF gap with optional informational freight/insurance reference band note (never subtracted). Non-mappable entities (`World`, `Areas, nes`, `Confidential`) render in a dedicated side rail below the map. HK/MO/TW/SG/EU remain strictly distinct. |
| **Offline HTML briefing charts** | Bundle interactive Apache ECharts locally inline inside exported HTML briefings (zero CDN calls) with `@media print` CSS for PDF/print output. |

### Round 3 — Operations, Security, Calculations & Kickoff
| Topic | Decision |
|---|---|
| **Manual refresh UX (`/operator`)** | Background async per-source refresh with live progress polling; continue serving `last_good` snapshot until atomic promotion completes. |
| **Backup trigger & retention** | Automatic local zip backup before each snapshot promotion + manual CLI (`python scripts/cli.py backup`), keeping the **last 5 archives** in `backups/` outside `data/`. |
| **Unit values & missing FX guards** | Suppress implied unit values whenever `quantity <= 0`, missing, or unit differs (never convert `kg <-> pieces`). Mark missing FX as `incompatible_currency` (never carry forward). |
| **Windows secret storage** | Plain gitignored local `.env` file + `.env.example` template (no OS Credential Manager popups). |
| **EN ↔ ZH-CN draft glossary scope** | Full industry glossary (**>= 220 terms**, covering trade, memory tech, supply chain, financials) delivered in Phase 0 as `status: draft` pending maintainer approval. |
| **Kickoff baseline** | PR #1 merged (`18240b0`), `main` synced. |

---

## 5. Deferred Modules & V1.1 Items

### Deferred Analytical Modules (Post-V1 / Phase 8)
Visible in the UI only as honest scope/planned/not-yet-available stubs (`config/modules/deferred_modules.yaml` added in Phase 1):
1. Company Master & Financials
2. Supply Chain & Capacity / Facilities
3. Demand Context
4. Prices & Cycle Indicators
5. Macroeconomic, Policy & Geopolitics
6. Forecasting
7. Investment Opinions / Human-Reviewed Rating Layer
8. Hosted Web-App Access for External/Boss Viewers

### Deferred UX & Ops Items (V1.1)
1. Local bookmarks and observation-linked research notes (`data/notes/`)
2. Live ZH-CN UI toggle (enabled after maintainer approves `docs/glossary_en_zh.yaml`)
3. Windows Task Scheduler automation (manual UI button + CLI refresh in V1)
