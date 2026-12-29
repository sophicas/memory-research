# Verification APIs & Remaining Action Items

**Updated:** 2026-12-29  
**Security note:** No API keys, tokens, or secrets are stored in this file. All configured keys live only in the gitignored local `.env` and encrypted **GitHub Actions Repository Secrets**.

---

## 1. Existing Configured Keys (15 Saved)

| Env / Secret Name | Region / Source | Status | Purpose |
| :--- | :--- | :--- | :--- |
| `FRED_API_KEY` | US — St. Louis Fed FRED | Saved (GitHub Secrets + `.env`) | Semiconductor industrial production, PPI, and macro context |
| `US_CENSUS_API_KEY` | US — Census Bureau International Trade | Saved (GitHub Secrets + `.env`) | HS6/HS10 US imports & exports (DRAM/Flash granularity) |
| `JAPAN_ESTAT_APP_ID` | Japan — e-Stat | Saved (GitHub Secrets + `.env`) | Japan customs trade & industrial statistics |
| `JP_EDINET_API_KEY` | Japan — FSA EDINET | Saved (GitHub Secrets + `.env`) | Kioxia and Japanese semiconductor filings |
| `KR_DART_API_KEY` | South Korea — FSS Open DART | Saved (GitHub Secrets + `.env`) | Samsung Electronics & SK hynix disclosures |
| `SEC_USER_AGENT` | US — SEC EDGAR | Saved (GitHub Secrets + `.env`) | Micron, WD/Sandisk, NVIDIA, Hyperscaler filings |
| `BEA_API_KEY` | US — Bureau of Economic Analysis | Saved (GitHub Secrets + `.env`) | US GDP, ICT/data-center CAPEX & trade accounts |
| `BLS_API_KEY` | US — Bureau of Labor Statistics (v2) | Saved (GitHub Secrets + `.env`) | Semiconductor PPI, import/export prices, wages |
| `DE_GENESIS_API_TOKEN` | Germany — Destatis GENESIS-Online | Saved (GitHub Secrets + `.env`) | Germany trade, industrial output & PPI check vs Eurostat `DE` |
| `MX_INEGI_API_TOKEN` | Mexico — INEGI Indicator Bank | Saved (GitHub Secrets + `.env`) | Electronics/server assembly trade & industrial indicators |
| `USITC_DATAWEB_API_KEY` | US — USITC DataWeb API | Saved *(JWT expires **2027-01-12**)* | Cross-verify US Census HS6/HS10 trade & HTS tariffs |
| `WTO_API_KEY` | Global — WTO Timeseries API | Saved (GitHub Secrets + `.env`) | Annual merchandise trade, ICT goods share & tariffs |
| `BOT_STATISTICS_API_TOKEN` | Thailand — Bank of Thailand Statistics | Saved (GitHub Secrets + `.env`) | Trade balance & industrial indices (ASEAN check) |
| `BOT_EXCHANGE_RATE_API_TOKEN` | Thailand — Bank of Thailand FX | Saved (GitHub Secrets + `.env`) | Official THB/USD FX normalization |
| `UN_COMTRADE_API_KEY` | Global — UN Comtrade v1 API | Saved (GitHub Secrets + `.env`) | Higher-quota HS `854232` bilateral trade incl. `KOR`, `CHN`, Asia hubs *(local-only pending UNSD redistribution permission)* |

---

## 2. Remaining Unaddressed Sources (No Key / Not Yet Catalogued)

| Country / Region | API / Source | Auth / Cost | Links | Purpose | Priority |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **South Korea** | **KOSIS Open API** (Statistics Korea) | Free key | https://kosis.kr/openapi/ | Semiconductor production, shipment & **inventory indices** (memory cycle turning points) | **High** |
| **South Korea** | **Bank of Korea ECOS Open API** | Free key (~1,000 calls/day) | [Portal](https://ecos.bok.or.kr/api/) · [Key Signup](https://ecos.bok.or.kr/api/#/AuthKeyApply) | KRW/USD FX, semiconductor export price indices & PPI | **High** |
| **South Korea** | **Korea Customs Portal (`tradedata.go.kr`)** | Keyless web portal | https://tradedata.go.kr/ | Manual HSK10 spot verification vs UN Comtrade `KOR` | Manual check |
| **India** | **MoSPI eSankhyiki & Commerce TRADESTAT** | Portal / web tables | [MoSPI](https://esankhyiki.mospi.gov.in/) · [TRADESTAT](https://tradestat.commerce.gov.in/) | Emerging assembly/test & server demand cross-checks (pair with UN Comtrade `IND`) | Low–Med |
| **Vietnam** | **UN Comtrade `VNM` mirror** | Uses `UN_COMTRADE_API_KEY` | — | Major electronics assembly hub (no stable public REST API confirmed) | Low–Med |

---

## 3. Unaddressed Implementation Priorities

### A. Build/Wire Adapters Using Saved Keys
- **US Census (`US_CENSUS_API_KEY`)** — wire live HS10 pull (`2017-01` → latest) into history panel for DRAM vs Flash split.
- **Japan e-Stat (`JAPAN_ESTAT_APP_ID`)** — wire live JP customs pull (`2017-01` → latest).
- **Disclosures (`JP_EDINET_API_KEY`, `KR_DART_API_KEY`, `SEC_USER_AGENT`)** — expand revenue, inventory days & CapEx extraction.
- **Verification & Macro (`USITC_DATAWEB_API_KEY`, `BEA_API_KEY`, `BLS_API_KEY`, `DE_GENESIS_API_TOKEN`, `MX_INEGI_API_TOKEN`, `BOT_*`, `WTO_API_KEY`, `UN_COMTRADE_API_KEY`)** — wire adapters as needed; refresh `USITC_DATAWEB_API_KEY` before **2027-01-12**.

### B. Wire Data Pulls for Already-Catalogued Keyless APIs (`config/sources/`)
- **FX & macro:** `fx_ecb.yaml` (EUR/USD for all 800,747 Eurostat rows), `fx_boj.yaml` (JPY/USD, CGPI, TANKAN), `macro_my_opendosm.yaml`, `macro_nl_cbs.yaml`, `macro_ca_statcan.yaml`, `policy_uk_hmrc_tariff.yaml`, and `macro_imf_wb_oecd.yaml`.
- **Asia hubs:** `trade_sg_singstat.yaml`, `trade_hk_csd.yaml`, `trade_tw_customs.yaml` / `fx_cbc_twd.yaml`.

### C. Remaining Free-Key Signups
- Sign up for **KOSIS Open API** and **Bank of Korea ECOS** (see Section 2).

### D. High-Value Non-Trade & Reconciliation Work
- **Semiconductor equipment trade (`HS 8486`)** via Eurostat / US Census / e-Stat / Comtrade (leads memory wafer capacity by 12–24 months).
- **Mirror-gap reconciliation report** (Exporter FOB vs Importer CIF) across Tier 1 hubs.

---

## 4. Constraints & Blocked Sources

- **`DATA_GO_KR_SERVICE_KEY` (`data.go.kr`):** Requires Korean account/identity verification — replaced by UN Comtrade `KOR` + `tradedata.go.kr` + ECOS/KOSIS + partner mirrors.
- **`trade_cn_gacc`, `qual_x_api_v2`, `DRAMeXchange`:** Remain blocked; no unauthorized scraping.
- **Third-party blogs (e.g., `moneyrecipe.blog`):** Human spot-check only, not an automated ingestion source.
- **UN Comtrade artifacts:** Keep local-only (excluded from repo & Cloud Run) pending written UNSD redistribution permission.
- **Gate 1:** Keep `config/app.yaml` (`gate_1_approved: false`, `live_ingestion_enabled: false`) closed until explicit sign-off.
