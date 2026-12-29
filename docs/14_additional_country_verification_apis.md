# Additional Country & Multilateral Verification APIs Directory

**Date:** 2026-12-29  
**Scope:** Official public APIs for expanding country-level trade, producer-price, macro/FX, industrial output, tariff, and cross-source mirror verification coverage in the Global Memory Industry Intelligence System (`sophicas/memory-research`).  
**Security note:** No API keys, tokens, or secrets are stored in this file. Configured keys live only in the gitignored local `.env` and encrypted **GitHub Actions Repository Secrets**.

---

## 1. Existing Configured Keys & Immediate Gaps

| Env / Secret Name | Region / Source | Status | Purpose |
| :--- | :--- | :--- | :--- |
| `FRED_API_KEY` | US — St. Louis Fed FRED | Saved (GitHub Secrets + `.env`) | Semiconductor industrial production, PPI, and macro context series |
| `US_CENSUS_API_KEY` | US — Census Bureau International Trade | Saved (GitHub Secrets + `.env`) | HS6/HS10 US imports & exports (DRAM/Flash granularity) |
| `JAPAN_ESTAT_APP_ID` | Japan — e-Stat (Ministry of Finance / Statistics Bureau) | Saved (GitHub Secrets + `.env`) | Japan customs trade & industrial statistics |
| `JP_EDINET_API_KEY` | Japan — FSA EDINET | Saved (GitHub Secrets + `.env`) | Kioxia and Japanese semiconductor filings / disclosures |
| `KR_DART_API_KEY` | South Korea — FSS Open DART | Saved (GitHub Secrets + `.env`) | Samsung Electronics & SK hynix corporate disclosures |
| `SEC_USER_AGENT` | US — SEC EDGAR | Saved (GitHub Secrets + `.env`) | Micron, Western Digital/Sandisk, NVIDIA, Hyperscaler 10-K/10-Q/8-K filings |
| `DATA_GO_KR_SERVICE_KEY` | South Korea — Public Data Portal (Korea Customs Service) | **Missing** | Official KR HSK10 trade exports/imports (DRAM/NAND/HBM verification) |

---

## 2. Country-by-Country Official APIs for Expansion & Verification

| Country / Region | API / Source | Auth / Cost | Signup / Docs Links | What It's Used For & Verification Role | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **South Korea** | **Bank of Korea ECOS Open API** | Free API key (~1,000 calls/day) | Portal: https://ecos.bok.or.kr/api/ <br> Key signup: https://ecos.bok.or.kr/api/#/AuthKeyApply | KRW/USD FX normalization, semiconductor export price indices, producer prices (PPI), BoP trade aggregates | Recommended (High) |
| **South Korea** | **KOSIS Open API** (Statistics Korea) | Free API key (registration) | https://kosis.kr/openapi/ | Semiconductor production, shipment, and **inventory indices** (critical for memory cycle turning points) | Recommended (High) |
| **South Korea** | **Korea Customs via data.go.kr** | Free service key | https://www.data.go.kr/ | Primary official KR HS10 (`HSK10`) trade to split DRAM vs Flash and cross-check UN Comtrade `KOR` | Missing key (`DATA_GO_KR_SERVICE_KEY`) |
| **United States** | **USITC DataWeb API** | Free account + token | Sign-in: https://dataweb.usitc.gov/sign-in <br> API guide: https://www.usitc.gov/sites/default/files/applications/dataweb/api/dataweb_query_api.html | Cross-verify US Census Bureau HS6/HS10 trade values, quantities, and HTS tariff/duty rates | Recommended (High) |
| **United States** | **BEA Data API** | Free API key | https://apps.bea.gov/api/signup/ | US GDP, ICT/data-center capital investment, and international trade accounts | Recommended (Medium) |
| **United States** | **BLS Public Data API** | Keyless v1 / Free key v2 | Docs: https://www.bls.gov/developers/home.htm <br> Key signup: https://data.bls.gov/registrationEngine/ | Semiconductor PPI, import/export price indices, electronics employment & wage benchmarks | Recommended (Medium) |
| **Japan** | **Bank of Japan Time-Series Data Search API** | **Keyless** JSON API (launched Feb 2026) | Portal: https://www.stat-search.boj.or.jp/index_en.html <br> Notice: https://www.boj.or.jp/en/statistics/outline/notice_2026/not260218a.htm <br> Manual: https://www.stat-search.boj.or.jp/info/api_manual_en.pdf | JPY/USD FX, corporate goods price index (CGPI), and TANKAN manufacturing sentiment/CAPEX | Ready (No key needed) |
| **Taiwan** | **Taiwan Open Data Platform** (`data.gov.tw`) | **Keyless** CSV/JSON (OGDL v1.0) | https://data.gov.tw/ | Taiwan customs trade releases & MOEA industrial/export order statistics (major memory packaging/foundry hub) | Ready (No key needed) |
| **EU / Euro Area** | **ECB Data Portal SDMX 2.1 API** | **Keyless** SDMX REST | Overview: https://data.ecb.europa.eu/help/api/overview <br> Guide: https://www.ecb.europa.eu/stats/accessing-our-data/html/index.en.html | Official EUR/USD FX rates for converting Eurostat Comext values and EU macro context | Ready (No key needed) |
| **Germany** | **Destatis GENESIS-Online API** | Free account token | https://www.destatis.de/EN/Service/OpenData/api-webservice.html | Independent Germany trade, industrial production, and PPI verification against Eurostat `DE` | Recommended (Medium) |
| **Netherlands** | **CBS StatLine Open Data OData API** | **Keyless** OData | Info: https://www.cbs.nl/en-gb/our-services/open-data/statline-as-open-data <br> Portal: https://opendata.cbs.nl/portal.html?_catalog=CBS&_la=en | Verify Netherlands port/re-export trade hub effects & semiconductor equipment context vs Eurostat `NL` | Ready (No key needed) |
| **United Kingdom** | **UK HMRC Trade Tariff API** | **Keyless** REST/JSON | Hub: https://hub.trade-tariff.service.gov.uk/ <br> Docs: https://www.api.gov.uk/hmrc/gov-uk-trade-tariff-api/ | Commodity code lookups (`854232` subheadings), duty rates, and import/export control measures | Ready (No key needed) |
| **Malaysia** | **OpenDOSM Official Open API** | **Keyless** REST/JSON | Portal: https://developer.data.gov.my/ <br> Docs: https://developer.data.gov.my/static-api/opendosm | Malaysia trade & semiconductor/E&E manufacturing indices (major assembly/test/packaging hub) | Ready (No key needed) |
| **Thailand** | **Bank of Thailand API Portal** | Free account + API key | Portal: https://portal.api.bot.or.th/ <br> Manual: https://portal.api.bot.or.th/manual | THB/USD FX, trade balance, and industrial indices for ASEAN verification | Recommended (Low–Med) |
| **Canada** | **Statistics Canada WDS / SDMX API** | **Keyless** JSON/SDMX | WDS: https://www.statcan.gc.ca/en/developers/wds <br> Hub: https://www.statcan.gc.ca/en/developers | North American trade & macro cross-checks alongside US data | Recommended (Low) |
| **Mexico** | **INEGI Indicator Bank API** | Free token | https://en.www.inegi.org.mx/servicios/api_indicadores.html | Electronics/server assembly trade & industrial indicators (nearshoring demand signal) | Recommended (Low) |

---

## 3. Global Multilateral APIs (Mirror Checks & Macro Verification)

| Scope | API / Source | Auth / Cost | Signup / Docs Links | What It's Used For & Verification Role | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Global** | **UN Comtrade Developer Portal** | Free subscription key (higher quota than keyless preview) | Developer portal: https://comtradedeveloper.un.org/ <br> API portal: https://comtrade.un.org/en/api-portal | Multi-country HS `854232` bilateral trade including China, Taiwan, US, KR, JP, MY, SG, HK, TH, VN (higher throughput & full history pulls) | Preview in use locally; free key recommended *(note UNSD redistribution rule below)* |
| **Global** | **WTO Timeseries API** | Free API key (up to 10,000 calls/hr) | https://apiportal.wto.org/ | Cross-verify annual merchandise trade aggregates, ICT goods shares, and bound/applied tariff profiles | Recommended (Medium) |
| **Global** | **OECD SDMX API** | **Keyless** SDMX REST | Guide: https://www.oecd.org/en/data/insights/data-explainers/2024/09/api.html <br> Explorer: https://data-explorer.oecd.org/ | Trade in Value Added (TiVA), business confidence, CLI leading indicators, and macro series | Ready (No key needed) |
| **Global** | **World Bank Indicators API v2 / Data360** | **Keyless** REST/JSON | v2 docs: https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation <br> Data360: https://data360.worldbank.org/en/api | Long-horizon GDP, electronics/high-tech export shares, macro normalization & deflators | Ready (No key needed) |
| **Global** | **IMF Data SDMX 2.1 / 3.0 API** | **Keyless** SDMX / JSON | IMF API: https://data.imf.org/en/Resource-Pages/IMF-API <br> DataMapper: https://www.imf.org/external/datamapper/api/help | Macro forecasts, FX, balance of payments, and global merchandise trade cross-checks | Ready (No key needed) |

---

## 4. Recommended Integration Order

1. **Keyless quick wins (zero signup required):**
   - **ECB Data Portal SDMX 2.1** (exact EUR/USD monthly rates for Eurostat Comext conversion)
   - **Bank of Japan Time-Series API** (JPY/USD + CGPI + TANKAN)
   - **OpenDOSM Malaysia** (key ASEAN semiconductor hub)
   - **CBS Netherlands OData** (port re-export anomaly checks on Eurostat `NL`)
   - **Taiwan Open Data (`data.gov.tw`)** (customs/MOEA memory & foundry context)
2. **Highest-value free-key signups:**
   - **Korea Customs (`data.go.kr`)** → `DATA_GO_KR_SERVICE_KEY` (fills the last major primary-source gap)
   - **Bank of Korea ECOS** + **KOSIS** (KR semiconductor inventory & export price indices)
   - **USITC DataWeb** (independent cross-check on US Census `854232` / HS10 DRAM vs NAND)
   - **UN Comtrade free subscription key** (faster, reliable multi-year Asia history pulls)
3. **Long-horizon macro & tariff verification:**
   - **WTO Timeseries API**, **OECD SDMX**, **IMF SDMX**, **World Bank Data360**, **BEA**, **BLS**, **Destatis**.

---

## 5. Compliance & Blocked Sources (Unchanged)

- **`trade_cn_gacc` (China Customs portal):** Remains **blocked** — no official public REST API or bulk CSV download; relies on session/anti-bot controls. Use **UN Comtrade** for China-reported trade data and partner mirror checks (`EU`, `US`, `JP`, `KR`, `TW`, `SG`, `HK`, `MY`).
- **`qual_x_api_v2` (X / Twitter):** Remains **blocked** (`handles: []`) pending paid official X API v2 access (`X_BEARER_TOKEN`). Do not scrape X.
- **`DRAMeXchange` / TrendForce commercial spot/contract pricing:** Remains **blocked** (paid/restricted license; no unauthorized scraping).
- **UN Comtrade public redistribution:** Keep raw UN Comtrade preview artifacts local-only (excluded from public repo and Cloud Run) until written UNSD redistribution permission is confirmed.
- **Gate 1:** `config/app.yaml` (`gate_1_approved: false`, `live_ingestion_enabled: false`) remains unchanged until explicit maintainer sign-off.
