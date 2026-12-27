# 06 — Rights & Licensing Decision Log

**Version:** `0.1.0`  
**Status:** `PENDING GATE 1 MAINTAINER SIGN-OFF`  
**`approved_by`:** `null` *(Maintainer is sole approver for Gate 1 and all subsequent gates — Q4)*  
**`approval_date`:** `null`  
**Project Usage Scope (Q3):** `personal, non-commercial research only`

---

## 1. Dual-Track Rights Principle (Locked Q3)

This project operates strictly for **personal, non-commercial research**. However, **each source's own terms remain independently controlling** and must never be assumed overridden by our personal scope:

- Where a source's terms restrict **internal-business**, **commercial**, or **trading-firm** use (even without external redistribution), that clause is explicitly flagged below so any future scope shift triggers a fresh legal review.
- Where a source's terms are **ambiguous** or **unresolved**, the project enforces strict safety rules:
  1. Do **not** automate access.
  2. Do **not** store raw responses.
  3. Retain only permitted citation metadata and notes.
  4. Record the exact unresolved question.
  5. Escalate to the maintainer before any real-data use.
- **Zero live trade, X, or RSS API calls** are authorized until Gate 1 sign-off below.

---

## 2. Per-Source Rights Decision Matrix

| `source_id` | Module | Tier | Status | Project Scope | Source's Own Terms / Commercial Clause | Automation | Raw Retention (24 mo target) | External Distribution | Decision Status | Sign-Off |
|---|---|---|---|---|---|---|---|---|---|---|
| `trade_un_comtrade` | trade | 6 | `candidate` | Personal, non-commercial | Terms distinguish free/academic vs commercial tiers; **flag trading-firm clause** | Official v1 API (key) | `unresolved` | `denied` | `pending_review` | `null` |
| `trade_us_census` | trade | 1 | `candidate` | Personal, non-commercial | U.S. gov public domain (17 U.S.C. § 105); non-endorsement required | Official Data API | `permitted` | `restricted` (project ban) | `pending_review` | `null` |
| `trade_eurostat_comext` | trade | 2 | `candidate` | Personal, non-commercial | EC reuse notice (CC BY 4.0 w/ third-party exceptions); verify DS-045409 | Official SDMX API | `permitted` | `restricted` (project ban) | `pending_review` | `null` |
| `trade_kr_customs` | trade | 1 | `candidate` | Personal, non-commercial | **KOGL license type unresolved** (Type 1 allows commercial; Types 2/4 restrict) | `data.go.kr` OpenAPI (key) | `unresolved` | `denied` | `unresolved` | `null` |
| `trade_tw_customs` | trade | 1 | `candidate` | Personal, non-commercial | Verify Taiwan OGDL v1.0 coverage on detailed CCC tables | `unresolved` (no scraping) | `unresolved` | `denied` | `unresolved` | `null` |
| `trade_jp_estat` | trade | 2 | `candidate` | Personal, non-commercial | Japan Gov Standard Terms (CC BY 4.0 compatible) w/ attribution | Official e-Stat API (appId) | `permitted` | `restricted` (project ban) | `pending_review` | `null` |
| `trade_cn_gacc` | trade | 1 | `candidate` | Personal, non-commercial | **Ambiguous/unresolved** — no confirmed public API; anti-bot restrictions | `denied` (manual only) | `unresolved` | `denied` | `ambiguous` | `null` |
| `trade_sg_singstat` | trade | 2 | `candidate` | Personal, non-commercial | Verify Singapore Open Data Licence per Table Builder resource | Official Table Builder API | `unresolved` | `restricted` (project ban) | `pending_review` | `null` |
| `trade_hk_csd` | trade | 2 | `candidate` | Personal, non-commercial | Verify DATA.GOV.HK terms per C&SD dataset | Official DATA.GOV.HK API | `unresolved` | `restricted` (project ban) | `pending_review` | `null` |
| `fx_ecb` | fx | 2 | `candidate` | Personal, non-commercial | ECB free public reuse w/ attribution & non-misrepresentation | Official SDMX API | `permitted` | `restricted` (project ban) | `pending_review` | `null` |
| `fx_bis` | fx | 2 | `candidate` | Personal, non-commercial | **Commercial/internal-use clause ambiguous**; verify BIS terms | Official SDMX API | `unresolved` | `denied` | `pending_review` | `null` |
| `filings_sec_edgar` | filings | 3 | `deferred` | Personal, non-commercial | U.S. public-domain filings; 10 req/s & `User-Agent` required | Official `data.sec.gov` | `permitted` | `restricted` (project ban) | `pending_review` | `null` |
| `filings_kr_dart` | filings | 3 | `deferred` | Personal, non-commercial | OpenDART terms unresolved (Phase 8) | Official OpenDART API | `unresolved` | `denied` | `unresolved` | `null` |
| `filings_tw_mops` | filings | 3 | `deferred` | Personal, non-commercial | TWSE OpenAPI / MOPS terms unresolved (Phase 8) | `unresolved` (no scraping) | `unresolved` | `denied` | `unresolved` | `null` |
| `filings_jp_edinet` | filings | 3 | `deferred` | Personal, non-commercial | EDINET API v2 terms unresolved (Phase 8) | Official API v2 (key) | `unresolved` | `denied` | `unresolved` | `null` |
| `prices_public_references` | prices | 7 | `blocked` | Personal, non-commercial | **Commercial paid licenses required** (e.g., TrendForce/DRAMeXchange) | `denied` (no scraping) | `denied` | `denied` | `denied` | `null` |
| `macro_fred` | macro | 2 | `deferred` | Personal, non-commercial | Per-series copyright varies (third-party series restricted) | Official FRED API (key) | `unresolved` | `denied` | `pending_review` | `null` |
| `macro_imf_wb_oecd` | macro | 6 | `deferred` | Personal, non-commercial | Mixed institution terms; split before Phase 8 | Official public APIs | `unresolved` | `denied` | `unresolved` | `null` |
| `policy_us_bis_export_controls` | policy | 5 | `deferred` | Personal, non-commercial | U.S. public domain (17 U.S.C. § 105) | Official Federal Register API | `permitted` | `restricted` (project ban) | `pending_review` | `null` |
| `policy_eu_eurlex_trade` | policy | 5 | `deferred` | Personal, non-commercial | EU reuse decision w/ attribution | Official EUR-Lex / RSS | `permitted` | `restricted` (project ban) | `pending_review` | `null` |
| `qual_sia` | qualitative | 6 | `candidate` | Personal, non-commercial | Copyrighted commentary; headline/URL/date citation only | `unresolved` (RSS check) | `denied` (no full text) | `denied` | `pending_review` | `null` |
| `qual_wsts` | qualitative | 6 | `candidate` | Personal, non-commercial | Paid Blue Book excluded; public press-release citation only | `denied` (no scraping) | `denied` | `denied` | `restricted` | `null` |
| `qual_semi` | qualitative | 6 | `candidate` | Personal, non-commercial | Copyrighted commentary; paid reports excluded | `unresolved` (RSS check) | `denied` (no full text) | `denied` | `pending_review` | `null` |
| `qual_oecd_semi` | qualitative | 5 | `candidate` | Personal, non-commercial | Check per-report license (citation link only for now) | N/A (manual) | `unresolved` | `denied` | `pending_review` | `null` |
| `qual_x_api_v2` | qualitative | 7 | `blocked` | Personal, non-commercial | **BLOCKED**: paid tier + `X_BEARER_TOKEN` + deletion compliance + blank handles | `denied` (blocked) | `denied` | `denied` | `denied` | `null` |

---

## 3. Gate 1 Sign-Off Checklist (Maintainer Only)

Before authorizing Phase 2 live API calls or smoke tests, the maintainer must review and sign off:

- [ ] Confirm which trade sources are cleared for Phase 2 live smoke tests (recommended first wave: `trade_us_census`, `trade_eurostat_comext`, `trade_jp_estat`, `trade_un_comtrade` once free API keys are placed in local `.env`).
- [ ] Confirm `fx_ecb` and `fx_bis` terms and TWD coverage strategy.
- [ ] Confirm `trade_cn_gacc` stays **manual-only / UN Comtrade fallback** (zero automated scraping).
- [ ] Confirm `trade_kr_customs` KOGL license type and `trade_tw_customs` / `trade_sg_singstat` / `trade_hk_csd` dataset-level terms.
- [ ] Confirm whether free public RSS feeds (`qual_sia`, `qual_semi`) may be polled daily (citation metadata only).
- [ ] Confirm `qual_x_api_v2` stays `blocked` (or record paid-tier approval, `X_BEARER_TOKEN` provisioning, and approved handle list).
- [ ] Confirm Natural Earth `1:50m` Admin-0 Countries provenance (`assets/geo/PROVENANCE.md`).

**Maintainer Approval:**
- `approved_by`: `null`
- `approval_date`: `null`
- `decision_notes`: *(Awaiting Gate 1 review)*
