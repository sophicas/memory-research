# Verification APIs & Free Expansion Directory

**Updated:** 2026-12-29  
**Focus:** **100% free / public APIs** to grow this project from memory (`HS 854232`) into a full **Global Semiconductor & Supply-Chain Intelligence Platform** (trade, filings, news, policy, logistics, energy, patents, R&D, and fab risk).  
**Security note:** No API keys, tokens, or secrets are stored in this file. Configured keys live only in gitignored `.env` and encrypted **GitHub Actions Repository Secrets**.

---

## 1. Existing Configured Keys (15 Saved)

| Env / Secret Name | Region / Source | Status | Purpose |
| :--- | :--- | :--- | :--- |
| `FRED_API_KEY` | US — St. Louis Fed FRED | Saved (GitHub Secrets + `.env`) | Semiconductor industrial production, PPI, and macro context |
| `US_CENSUS_API_KEY` | US — Census Bureau International Trade | Saved (GitHub Secrets + `.env`) | HS6/HS10 US imports & exports (DRAM/Flash granularity, `HS 8486` equipment, `HS 8471` servers) |
| `JAPAN_ESTAT_APP_ID` | Japan — e-Stat | Saved (GitHub Secrets + `.env`) | Japan customs trade & industrial statistics |
| `JP_EDINET_API_KEY` | Japan — FSA EDINET | Saved (GitHub Secrets + `.env`) | Kioxia and Japanese semiconductor filings |
| `KR_DART_API_KEY` | South Korea — FSS Open DART | Saved (GitHub Secrets + `.env`) | Samsung Electronics & SK hynix disclosures |
| `SEC_USER_AGENT` | US — SEC EDGAR | Saved (GitHub Secrets + `.env`) | Micron, WD/Sandisk, NVIDIA, Hyperscaler CapEx filings |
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

## 2. Free APIs Still Worth Adding (Signup Required — No Paid Plans)

| Domain | API / Source | Free Tier Limit | Signup / Docs | What It Unlocks (Beyond Memory Trade) | Priority |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **KR Cycle & Inventory** | **KOSIS Open API** (Statistics Korea) | Free key | https://kosis.kr/openapi/ | Semiconductor production, shipment & **inventory indices** (memory cycle turning points) | **High** |
| **KR FX & Prices** | **Bank of Korea ECOS Open API** | Free key (~1,000 calls/day) | [Portal](https://ecos.bok.or.kr/api/) · [Key Signup](https://ecos.bok.or.kr/api/#/AuthKeyApply) | KRW/USD FX, semiconductor export price indices & PPI | **High** |
| **News & Earnings** | **Finnhub API** | Free key (US earnings calendar 1 mo, company news 1 yr) | [Signup](https://finnhub.io/) · [Docs](https://finnhub.io/docs/api) | Free company news, market news & earnings calendar for MU, NVDA, AMD, WDC, hyperscalers | **High** |
| **News & Sentiment** | **Marketaux Financial News API** | Free self-serve tier (80+ markets, 5,000+ sources) | https://www.marketaux.com/ | Entity-tagged semiconductor news & sentiment (free alternative to X API v2) | **Medium–High** |
| **News Headlines** | **GNews API** | Free tier (80,000+ sources, 41 languages) | https://gnews.io/ | Multilingual news coverage across KR/JP/TW/CN/EU semiconductor events | Medium |
| **Energy / AI Power** | **US EIA Open Data API v2** | Free key | [Portal](https://www.eia.gov/opendata/) · [Register](https://www.eia.gov/opendata/register.php) | Electricity & natural gas prices / generation for fab & AI data-center power demand | **Medium–High** |
| **R&D & Tech Tracking** | **OpenAlex API** | Free key ($1/day free budget) | [Signup](https://openalex.org/signup?redirect=/settings/api-key) · [Docs](https://help.openalex.org/api/) | Research paper velocity for HBM, CXL, 3D NAND, GAA, optical interconnects by company/university | Medium |
| **Patents** | **USPTO Open Data Portal API** | Free key *(needs USPTO.gov + ID.me verification)* | [Portal](https://data.uspto.gov/) · [Guide](https://data.uspto.gov/apis/getting-started) | Patent filings & foreign priority tracking across Samsung, SK hynix, Micron, TSMC, ASML | Low–Med |
| **India Cross-Check** | **MoSPI eSankhyiki & TRADESTAT** | Free web portals | [MoSPI](https://esankhyiki.mospi.gov.in/) · [TRADESTAT](https://tradestat.commerce.gov.in/) | Emerging assembly/test & server demand cross-checks (pair with UN Comtrade `IND`) | Low–Med |
| **KR Manual Check** | **Korea Customs (`tradedata.go.kr`)** | Keyless web portal | https://tradedata.go.kr/ | Manual HSK10 spot verification vs UN Comtrade `KOR` | Manual check |

---

## 3. Newly Added & Verified Keyless Sources (No Key Needed)

All already in `config/sources/` as `status: candidate` (Gate 1 remains closed):
- **Entity Master:** [filings_gleif_lei.yaml](file:///home/antigravity/sophicas/memory-research/config/sources/filings_gleif_lei.yaml) — **GLEIF Global LEI Index API** (`HTTP 200`, CC0 — links subsidiaries & parent groups globally).
- **Fab Climate/Water Risk:** [policy_open_meteo_risk.yaml](file:///home/antigravity/sophicas/memory-research/config/sources/policy_open_meteo_risk.yaml) — **Open-Meteo API** (`HTTP 200`, non-commercial `<10k/day` — drought, heat & storm risk for TW/JP/KR/US/SG/MY fabs).
- **Fab Seismic Risk:** [policy_usgs_seismic_risk.yaml](file:///home/antigravity/sophicas/memory-research/config/sources/policy_usgs_seismic_risk.yaml) — **USGS Earthquake Hazards API** (`HTTP 200`, public domain).
- **FX / Macro / Policy:** `fx_ecb.yaml`, `fx_boj.yaml`, `macro_my_opendosm.yaml`, `macro_nl_cbs.yaml`, `macro_ca_statcan.yaml`, `policy_uk_hmrc_tariff.yaml`, `policy_us_bis_export_controls.yaml` (Federal Register verified `HTTP 200`), `macro_imf_wb_oecd.yaml` (IMF DataMapper verified `HTTP 200`), plus **IMF PortWatch** (https://portwatch.imf.org/ — daily port calls & chokepoints via ArcGIS REST).
- **Free News RSS (no key, zero rate limits):** Use official **RSS/Atom** feeds for US Federal Register/BIS, SEC EDGAR 8-K, EU Commission, and Google News RSS queries for semiconductor/memory alerts.

---

## 4. Unaddressed Implementation Priorities

1. **Wire saved-key adapters:** `US_CENSUS_API_KEY` (HS10 DRAM/Flash + `HS 8486` equipment + `HS 8471` servers), `JAPAN_ESTAT_APP_ID`, disclosures (`JP_EDINET_API_KEY`, `KR_DART_API_KEY`, `SEC_USER_AGENT` for hyperscaler CapEx & company master), verification/macro (`USITC`, `BEA`, `BLS`, `DE_GENESIS`, `MX_INEGI`, `BOT_*`, `WTO`, `UN_COMTRADE`). Refresh `USITC_DATAWEB_API_KEY` before **2027-01-12**.
2. **Wire keyless pulls:** `fx_ecb.yaml` (EUR/USD for all 800,747 Eurostat rows), `fx_boj.yaml`, `filings_gleif_lei.yaml`, `policy_usgs_seismic_risk.yaml`, `policy_open_meteo_risk.yaml`, `policy_us_bis_export_controls.yaml`, `trade_sg_singstat.yaml`, `trade_hk_csd.yaml`, `trade_tw_customs.yaml`, `filings_tw_mops.yaml`.
3. **Mirror-gap reconciliation report:** Automated Exporter FOB vs Importer CIF audit across Tier 1 hubs.
4. **Add free-tier news/RSS aggregator:** Official BIS/SEC/EU RSS + Finnhub/Marketaux (free keys) once added.

---

## 5. Constraints & Explicitly Skipped Paid Sources

- **Skipped (paid only — using free proxies instead):** **DRAMeXchange/TrendForce** (proxy: BLS PPI + BoJ CGPI + HS10 unit values), **IDC/Gartner/Counterpoint** (proxy: `HS 8471` imports + hyperscaler CapEx), **SEMI/Omdia/Yole** (proxy: `HS 8486` equipment trade + filings), **X API v2** (proxy: official RSS + Finnhub/Marketaux free tiers + GDELT when not 429).
- **Unavailable / Blocked:** `DATA_GO_KR_SERVICE_KEY` (requires Korean account), `trade_cn_gacc`, `qual_x_api_v2`.
- **UN Comtrade artifacts:** Local-only pending written UNSD redistribution permission.
- **Gate 1:** Keep `config/app.yaml` (`gate_1_approved: false`, `live_ingestion_enabled: false`) closed until explicit sign-off.
