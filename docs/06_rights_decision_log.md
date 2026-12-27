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
| `trade_un_comtrade` | trade | 6 | `candidate` | Personal, non-commercial | Sec. 5+ blocked to automated fetch (trading-firm & retention `UNVERIFIED`); preview 500/call, free key 500/d & 100k/call | Official v1 API (`UN_COMTRADE_API_KEY`) | `unresolved` | `denied` | `HOLD_AMBIGUOUS` | `null` |
| `trade_us_census` | trade | 1 | `candidate` | Personal, non-commercial | ToS (2026-04-14) verified: verbatim non-endorsement notice + 13 U.S.C. §§ 8–9 anti-re-identification | Official Data API (**key REQUIRED**: `US_CENSUS_API_KEY`) | `permitted` | `restricted` (project ban) | `APPROVE_WITH_KEY` | `null` |
| `trade_eurostat_comext` | trade | 2 | `candidate` | Personal, non-commercial | CC BY 4.0; **3 commercial exceptions** (non-EU/EFTA, LI/CH declaring, AT CN8); non-commercial unrestricted | Official SDMX API (`DS-045409` active; <500k sync / 500k–5M async) | `permitted` | `restricted` (project ban) | `APPROVE` | `null` |
| `trade_kr_customs` | trade | 1 | `candidate` | Personal, non-commercial | Dataset `15100475`: `이용허락범위 제한 없음` (unlimited scope, free); **EXACT USD (`달러`)**, NOT `$1,000` | `apis.data.go.kr/1220000/nitemtrade/getNitemtradeList` (`DATA_GO_KR_SERVICE_KEY`) | `permitted` | `restricted` (project ban) | `APPROVE_WITH_KEY` | `null` |
| `trade_tw_customs` | trade | 1 | `candidate` | Personal, non-commercial | OGDL v1.0 verified for `data.gov.tw` CSVs (strict `顯名聲明` Sec. 3.2); GA30 coverage ambiguous | No official REST API confirmed for CCC 11-digit monthly trade | `unresolved` | `denied` | `HOLD_AMBIGUOUS` | `null` |
| `trade_jp_estat` | trade | 2 | `candidate` | Personal, non-commercial | Japan Gov Std v2.0 (CC BY 4.0) + API ToU Sec. 3 dynamic throttling | e-Stat v3.0 (100k/call, `JAPAN_ESTAT_APP_ID`) + TSDL 9-digit CSVs | `permitted` | `restricted` (project ban) | `APPROVE_WITH_KEY` | `null` |
| `trade_cn_gacc` | trade | 1 | `candidate` | Personal, non-commercial | **No open-data or commercial license published** | `denied` (no REST API / bulk CSV; manual only) | `unresolved` | `denied` | `BLOCK` | `null` |
| `trade_sg_singstat` | trade | 2 | `candidate` | Personal, non-commercial | **Singapore ODL v1.0** verified (worldwide, perpetual, commercial & non-commercial) | Table Builder API `T010001`/`T010002` (100/min, 5k cursor) | `permitted` | `restricted` (project ban) | `APPROVE` | `null` |
| `trade_hk_csd` | trade | 2 | `candidate` | Personal, non-commercial | **DATA.GOV.HK T&C v1.2** (2025-05-26) commercial & non-commercial w/ attribution | **Trade-IDDS JSON API** (`tradeidds.censtatd.gov.hk`; check `API_eng.pdf`) | `unresolved` | `restricted` (project ban) | `APPROVE` *(Trade-IDDS)* | `null` |
| `fx_ecb` | fx | 2 | `candidate` | Personal, non-commercial | ESCB Reuse Policy verified (free public good; quote `"Source: ECB statistics."`) | Official SDMX API (**TWD ABSENT — blocked for TWD**) | `permitted` | `restricted` (project ban) | `APPROVE` *(non-TWD)* | `null` |
| `fx_bis` | fx | 2 | `candidate` | Personal, non-commercial | `M.TW.TWD.E` confirmed; commercial inclusion cannot add charges; HTTP 503 during live check | Official SDMX API (`stats.bis.org`; CBC `BP01D01en` fallback) | `unresolved` | `denied` | `HOLD_AMBIGUOUS` | `null` |
| `filings_sec_edgar` | filings | 3 | `deferred` | Personal, non-commercial | U.S. public-domain filings; 10 req/s & `SEC_USER_AGENT` required | Official `data.sec.gov` | `permitted` | `restricted` (project ban) | `pending_review` | `null` |
| `filings_kr_dart` | filings | 3 | `deferred` | Personal, non-commercial | OpenDART terms (`engopendart.fss.or.kr/intro/terms.do`), ~20k/day, `corp_code` required | Official OpenDART API (`KR_DART_API_KEY`) | `unresolved` | `denied` | `unresolved` | `null` |
| `filings_tw_mops` | filings | 3 | `deferred` | Personal, non-commercial | TWSE OpenAPI latest-period snapshot only; direct MOPS may block cloud IPs | Official TWSE OpenAPI (`t187ap05_L`) | `unresolved` | `denied` | `unresolved` | `null` |
| `filings_jp_edinet` | filings | 3 | `deferred` | Personal, non-commercial | Japan Gov Std v2.0 / PDL 1.0 (Kioxia `285A` / `E35948`) | Official API v2 (`JP_EDINET_API_KEY`) | `unresolved` | `denied` | `unresolved` | `null` |
| `prices_public_references` | prices | 7 | `blocked` | Personal, non-commercial | **Commercial paid licenses required** (e.g., TrendForce/DRAMeXchange) | `denied` (no scraping) | `denied` | `denied` | `denied` | `null` |
| `macro_fred` | macro | 2 | `deferred` | Personal, non-commercial | Per-series copyright varies (third-party series restricted) | Official FRED API (key) | `unresolved` | `denied` | `pending_review` | `null` |
| `macro_imf_wb_oecd` | macro | 6 | `deferred` | Personal, non-commercial | Mixed institution terms; split before Phase 8 | Official public APIs | `unresolved` | `denied` | `unresolved` | `null` |
| `policy_us_bis_export_controls` | policy | 5 | `deferred` | Personal, non-commercial | U.S. public domain (17 U.S.C. § 105); 2,000-result cap | Official Federal Register API / RSS | `permitted` | `restricted` (project ban) | `pending_review` | `null` |
| `policy_eu_eurlex_trade` | policy | 5 | `deferred` | Personal, non-commercial | EU reuse decision w/ attribution | Official EUR-Lex / RSS | `permitted` | `restricted` (project ban) | `pending_review` | `null` |
| `qual_sia` | qualitative | 6 | `candidate` | Personal, non-commercial | Copyrighted commentary; RSS URL & ToS remain `UNVERIFIED` | `unresolved` (keep `tos_allows_automation: false`) | `denied` (no full text) | `denied` | `pending_review` | `null` |
| `qual_wsts` | qualitative | 6 | `candidate` | Personal, non-commercial | Paid Blue Book excluded; public press-release citation only | `denied` (no scraping) | `denied` | `denied` | `restricted` | `null` |
| `qual_semi` | qualitative | 6 | `candidate` | Personal, non-commercial | SEMI ToU bars copying/mirroring without written consent; RSS `UNVERIFIED` | `unresolved` (keep `tos_allows_automation: false`) | `denied` (no full text) | `denied` | `pending_review` | `null` |
| `qual_oecd_semi` | qualitative | 5 | `candidate` | Personal, non-commercial | Check per-report license (citation link only for now) | N/A (manual) | `unresolved` | `denied` | `pending_review` | `null` |
| `qual_x_api_v2` | qualitative | 7 | `blocked` | Personal, non-commercial | **BLOCKED**: paid tier + `X_BEARER_TOKEN` + deletion compliance + `handles: []` (5 verified candidates noted in comment only) | `denied` (blocked) | `denied` | `denied` | `denied` | `null` |

---

## 3. Gate 1 Sign-Off Checklist (Maintainer Only)

> **Recommended enablement order (from 2026-12-28 independent research review):**  
> **Wave 1 (keyless `APPROVE`):** `trade_eurostat_comext`, `trade_sg_singstat`, `trade_hk_csd` (via Trade-IDDS after reading `API_eng.pdf`), `fx_ecb` (non-TWD only).  
> **Wave 2 (`APPROVE_WITH_KEY` after provisioning free `.env` keys):** `trade_us_census` (`US_CENSUS_API_KEY`), `trade_kr_customs` (`DATA_GO_KR_SERVICE_KEY`, exact USD), `trade_jp_estat` (`JAPAN_ESTAT_APP_ID`).  
> **Hold (`HOLD_AMBIGUOUS`):** `trade_un_comtrade` (manual Sec. 5+ check), `trade_tw_customs` (no CCC REST API), `fx_bis` (HTTP 503 / CBC `BP01D01en` fallback).  
> **Keep Blocked (`BLOCK`):** `trade_cn_gacc`, `Moneyrecipe` (`docs/07_rejected_sources_log.md`), `qual_x_api_v2`.

Before authorizing live API calls or smoke tests, the maintainer must review and sign off:

- [ ] Sign off **Wave 1 (keyless)** sources (`trade_eurostat_comext`, `trade_sg_singstat`, `trade_hk_csd`, `fx_ecb` non-TWD).
- [ ] Provision free local `.env` keys & sign off **Wave 2** (`US_CENSUS_API_KEY`, `DATA_GO_KR_SERVICE_KEY`, `JAPAN_ESTAT_APP_ID`).
- [ ] Manually inspect the 3 browser-blocked docs: UN Comtrade License Sec. 5+, HK Trade-IDDS `API_eng.pdf`, and Taiwan CCC `8542.32.00.*` CSV on `data.gov.tw` (plus re-test `stats.bis.org` after HTTP 503 clears).
- [ ] Confirm `trade_cn_gacc` stays **BLOCK** (manual-only / UN Comtrade fallback).
- [ ] Confirm `qual_x_api_v2` stays `blocked` (or approve paid tier, `X_BEARER_TOKEN`, and handle selection).
- [ ] Confirm Natural Earth `1:50m` Admin-0 Countries provenance (`assets/geo/PROVENANCE.md`).

**Maintainer Approval:**
- `approved_by`: `null`
- `approval_date`: `null`
- `decision_notes`: *(Awaiting Gate 1 review)*
