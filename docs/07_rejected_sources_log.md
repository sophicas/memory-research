# 07 — Rejected, Deferred & Unverified Sources Log

**Version:** `0.1.0`  
**Status:** `PENDING GATE 1 MAINTAINER SIGN-OFF`  
**Purpose:** Explicitly track discovery leads, commercial/paywalled feeds, scraping targets, and deferred sources that **must NOT** be added to authoritative production trade ingestion without full provenance and rights clearance.

---

## 1. Unverified Discovery Leads

### 1.1 Moneyrecipe (Korean RAM Export Data Lead) — `UNVERIFIED_LEAD`

- **Classification:** Unverified discovery lead (**NOT** an authoritative trade source; intentionally excluded from `config/sources/`).
- **Status:** `REJECTED` / `UNVERIFIED_LEAD` (not approved for production)
- **2026-12-28 Research Finding:** Operates at `https://moneyrecipe.blog/export-statistics/` and repackages upstream **TRASS** 10-day/20-day provisional exports extrapolated by working days. Fails **7 of 9** governance criteria (legal publisher, exact HSK mapping / whether `8542.32-3000` HBM/MCP is included, units, ToS, retention, attribution, and API are all `UNVERIFIED`). Use official **`trade_kr_customs` (`data.go.kr` dataset `15100475`)** or **TRASS (`bandtrass.or.kr`)** directly.
- **Governing Rule:**
  > Moneyrecipe may be investigated strictly as a discovery lead for Korean RAM export data, but it **must not** be used as authoritative production data until all nine criteria below are independently verified. Its figures **must not** be mixed with official Korea Customs / UN Comtrade figures without a documented, reproducible comparison.
- **Required Verification Checklist Before Any Use:**
  1. **Provenance** — Confirm original upstream data publisher (is it repackaging Korea Customs Service / `data.go.kr` / KITA / Trass?).
  2. **Definitions** — Confirm customs regime, direct exports vs. re-exports, provisional vs. finalized series.
  3. **Coverage** — Confirm reporters, partners, historical depth, and missing months/partners.
  4. **Product semantics** — Confirm exact HSK 10-digit or proprietary mapping behind any "RAM" label (verify whether HBM, DDR4, DDR5, or modules are conflated or separated).
  5. **Units** — Confirm currency (`USD` vs `KRW`), scaling (`USD` vs `$1,000`), and physical quantity units (`kg` vs `units`).
  6. **Licensing** — Confirm Terms of Use, commercial/internal-business clause, and redistribution prohibitions.
  7. **Retention** — Confirm whether raw downloads/exports may be retained locally (24-month target).
  8. **Automation** — Confirm whether an official API exists (scraping or bypassing anti-bot controls is strictly prohibited).
  9. **Attribution** — Confirm required citation of both upstream official source and intermediary platform.
- **Current Action:** Keep excluded from `config/sources/` and from all quantitative pipelines, rankings, and totals. Use official Korea Customs Service (`trade_kr_customs`) and UN Comtrade (`trade_un_comtrade`) as the authoritative candidates for Korean trade flows.

---

## 2. Commercial / Restricted Price Benchmarks (Blocked — No Budget or License)

| Source / Vendor | Reason Blocked / Rejected | Action |
|---|---|---|
| **TrendForce / DRAMeXchange** | Proprietary commercial benchmarks; paid license required; terms prohibit unauthorized scraping, local bulk retention, and redistribution. | Recorded as blocked placeholder in `config/sources/prices_public_references.yaml`. **Never scrape.** Revisit only if maintainer explicitly approves commercial license & budget post-V1. |
| **WSTS Detailed Blue Book** | Paid membership/subscription dataset; redistributing or automating tables is unauthorized. | Only public press-release citations are catalogued (`config/sources/qualitative/qual_wsts.yaml`) as isolated `INTERPRETATION` leads. |
| **Paid SEMI Market Reports** | Commercial subscription reports; unauthorized storage/scraping prohibited. | Only public news/press-release citations are catalogued (`config/sources/qualitative/qual_semi.yaml`). |
| **Other Paid Chip/Memory Trackers (Omdia, TechInsights, Yole, IDC, etc.)** | Commercial paid licenses required; no budget approved in V1. | Not added to V1 pipelines; revisit only with explicit maintainer budget & rights approval. |

---

## 3. Blocked Access Channels

| Channel | Reason Blocked | Unblocking Requirement |
|---|---|---|
| **Unofficial X / Twitter Scraping** | Violates X Terms of Service and project anti-scraping rules. | Strictly prohibited. Only official **X API v2** (`config/sources/qualitative/qual_x_api_v2.yaml`) is catalogued, currently **`blocked`** awaiting paid tier approval, `X_BEARER_TOKEN` in `.env`, deletion-compliance design, and maintainer-supplied handle list. |
| **Automated Scraping of China GACC Portal** | No confirmed official open public REST API; potential anti-bot/CAPTCHA controls. | Marked `ambiguous` / manual-only in `config/sources/trade_cn_gacc.yaml`. Use official UN Comtrade China reporting as the automated fallback candidate. |
| **Unauthorized Scraping of Commercial/National Portals** | Violates project governance and source Terms of Use. | Never scrape portals or bypass CAPTCHAs/paywalls/rate limits. |

---

## 4. Deferred Modules (Catalogued Only — Not Yet Ingested in V1)

These modules are catalogued as documentation only in Phase 1 and tracked in `config/modules/deferred_modules.yaml`:
- Company Master & Financials (`filings_sec_edgar`, `filings_kr_dart`, `filings_tw_mops`, `filings_jp_edinet`)
- Supply Chain & Capacity
- Demand Context
- Prices & Cycle Indicators (`prices_public_references`)
- Macroeconomic, Policy & Geopolitical Data (`macro_fred`, `macro_imf_wb_oecd`, `policy_us_bis_export_controls`, `policy_eu_eurlex_trade`)
- Forecasting & Investment Opinions
- Boss-facing hosted web application
