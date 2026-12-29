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
| `BEA_API_KEY` | US — Bureau of Economic Analysis (BEA) | Saved (GitHub Secrets + `.env`) | US GDP, ICT/data-center capital investment, and international trade accounts |
| `BLS_API_KEY` | US — Bureau of Labor Statistics (BLS v2) | Saved (GitHub Secrets + `.env`) | Semiconductor PPI, import/export price indices, electronics employment & wages |
| `DE_GENESIS_API_TOKEN` | Germany — Destatis GENESIS-Online | Saved (GitHub Secrets + `.env`) | Independent Germany trade, industrial production & PPI check vs Eurostat `DE` |
| `MX_INEGI_API_TOKEN` | Mexico — INEGI Indicator Bank | Saved (GitHub Secrets + `.env`) | Electronics/server assembly trade & industrial indicators (nearshoring demand) |
| `USITC_DATAWEB_API_KEY` | US — USITC DataWeb API | Saved (GitHub Secrets + `.env`) *(JWT expires 2027-01-12)* | Cross-verify US Census HS6/HS10 trade values, quantities & HTS tariff/duty rates |
| `WTO_API_KEY` | Global — WTO Timeseries API | Saved (GitHub Secrets + `.env`) | Cross-verify annual merchandise trade aggregates, ICT goods shares & tariffs |
| `BOT_STATISTICS_API_TOKEN` | Thailand — Bank of Thailand Statistics API | Saved (GitHub Secrets + `.env`) | Trade balance & industrial indices for ASEAN verification |
| `BOT_EXCHANGE_RATE_API_TOKEN` | Thailand — Bank of Thailand Exchange Rate API | Saved (GitHub Secrets + `.env`) | Official THB/USD FX normalization |
| `UN_COMTRADE_API_KEY` | Global — UN Comtrade v1 API (`Ocp-Apim-Subscription-Key`) | Saved (GitHub Secrets + `.env`) | Higher-quota multi-country HS `854232` bilateral trade incl. `KOR`, `CHN`, `USA`, `JPN`, `MYS`, `SGP`, `HKG`, `THA`, `VNM` |
| `DATA_GO_KR_SERVICE_KEY` | South Korea — Public Data Portal (Korea Customs Service) | **Unavailable (Korean account required)** | Requires Korean identity/phone verification; replaced by UN Comtrade `KOR` + `tradedata.go.kr` + ECOS/KOSIS + partner mirrors |

---

## 2. Should We Integrate Every Country? (Tiered Hub Strategy)

**No — integrating a dedicated national API for every country is not useful.**

For global memory semiconductors (`HS 854232` — DRAM, NAND/NOR Flash, SRAM, HBM), trade and production are heavily concentrated in ~12–15 manufacturing, packaging/testing (OSAT), re-export, and hyperscaler-demand hubs. Building and maintaining 190+ national API adapters brings sharply diminishing returns:
- **High noise & small volumes:** Most remaining economies are small net importers whose values are already captured accurately as **partners** in Tier 1 reporters (EU-27, US, KR, JP, TW, SG, HK) and **UN Comtrade**.
- **Re-export & customs mismatches:** Mirror discrepancies (FOB vs CIF, shipment timing, bonded warehouses in HK/SG/NL) are better solved by cross-checking the **major hubs**, not by adding dozens of low-volume reporters with incompatible HS10 taxonomies.
- **Maintenance cost:** Each national API has its own schema, revision lag, rate limits, and endpoint changes.

Instead, use a **3-tier coverage strategy**:

| Tier | Role in Memory Supply Chain | Countries / Economies | Data Strategy |
| :--- | :--- | :--- | :--- |
| **Tier 1 — Core Hubs** | Wafer fabs, HBM/DRAM/NAND production, major export controls & hyperscaler demand | South Korea, United States, Japan, Taiwan, China (via mirror/Comtrade), EU-27 (esp. DE, NL) | **Primary official national APIs** + HS8/HS10 granularity (`DRAM` vs `Flash` split) + FX/PPI/inventory context |
| **Tier 2 — OSAT, Re-export & Demand Hubs** | Assembly/test/packaging, bonded distribution, server assembly, emerging demand | Singapore, Hong Kong, Malaysia, Thailand, Vietnam, India, UK, Canada, Mexico | **Targeted keyless/free official APIs** where easy (SG, HK, MY, UK, CA, TH, MX); rely on **UN Comtrade** otherwise |
| **Tier 3 — Long Tail (~190 Economies)** | Smaller downstream import markets | Rest of world | **Multilateral APIs only** (UN Comtrade, WTO, IMF, OECD, World Bank) — zero bespoke national adapters |

---

## 3. Country-by-Country Official APIs for Expansion & Verification

| Country / Region | API / Source | Auth / Cost | Signup / Docs Links | What It's Used For & Verification Role | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **South Korea** | **Bank of Korea ECOS Open API** | Free API key (~1,000 calls/day) | Portal: https://ecos.bok.or.kr/api/ <br> Key signup: https://ecos.bok.or.kr/api/#/AuthKeyApply | KRW/USD FX normalization, semiconductor export price indices, producer prices (PPI), BoP trade aggregates | Recommended (High) |
| **South Korea** | **KOSIS Open API** (Statistics Korea) | Free API key (registration) | https://kosis.kr/openapi/ | Semiconductor production, shipment, and **inventory indices** (critical for memory cycle turning points) | Recommended (High) |
| **South Korea** | **Korea Customs via data.go.kr** | Free service key *(Korean account required)* | https://www.data.go.kr/ | Primary official KR HS10 (`HSK10`) trade to split DRAM vs Flash | Unavailable to non-residents *(replaced below)* |
| **South Korea** | **Korea Customs Trade Statistics (`tradedata.go.kr`)** | **Keyless** web portal (Korean w/ English menu) | https://tradedata.go.kr/ | Official monthly KR trade statistics & HSK10 spot verification / manual CSV checks | Ready for manual verification |
| **United States** | **USITC DataWeb API** | Free account + token | Sign-in: https://dataweb.usitc.gov/sign-in <br> API guide: https://www.usitc.gov/sites/default/files/applications/dataweb/api/dataweb_query_api.html | Cross-verify US Census Bureau HS6/HS10 trade values, quantities, and HTS tariff/duty rates | **Key saved** (`USITC_DATAWEB_API_KEY`, exp. 2027-01-12) |
| **United States** | **BEA Data API** | Free API key | https://apps.bea.gov/api/signup/ | US GDP, ICT/data-center capital investment, and international trade accounts | **Key saved** (`BEA_API_KEY`) |
| **United States** | **BLS Public Data API** | Keyless v1 / Free key v2 | Docs: https://www.bls.gov/developers/home.htm <br> Key signup: https://data.bls.gov/registrationEngine/ | Semiconductor PPI, import/export price indices, electronics employment & wage benchmarks | **Key saved** (`BLS_API_KEY`) |
| **Japan** | **Bank of Japan Time-Series Data Search API** | **Keyless** JSON API (launched Feb 2026) | Portal: https://www.stat-search.boj.or.jp/index_en.html <br> Notice: https://www.boj.or.jp/en/statistics/outline/notice_2026/not260218a.htm <br> Manual: https://www.stat-search.boj.or.jp/info/api_manual_en.pdf | JPY/USD FX, corporate goods price index (CGPI), and TANKAN manufacturing sentiment/CAPEX | **Catalogued** (`fx_boj.yaml`, HTTP 200 verified) |
| **Taiwan** | **Taiwan Open Data Platform** (`data.gov.tw`) | **Keyless** CSV/JSON (OGDL v1.0) | https://data.gov.tw/ | Taiwan customs trade releases & MOEA industrial/export order statistics (major memory packaging/foundry hub) | Catalogued (`trade_tw_customs.yaml` / `fx_cbc_twd.yaml`) |
| **Singapore** | **SingStat Table Builder Developer API** | **Keyless** JSON (OpenAPI 3.0) | Docs: https://tablebuilder.singstat.gov.sg/view-api/for-developers <br> OpenAPI: https://tablebuilder.singstat.gov.sg/view-api/for-developers/openapi | Major memory fab & regional logistics hub (Micron/WD/Sandisk) — industrial production, trade & price indices | **Catalogued** (`trade_sg_singstat.yaml`, HTTP 200 verified) |
| **Hong Kong** | **C&SD Hong Kong Data API** | **Keyless** JSON (EN/TC/SC) | APIs: https://www.censtatd.gov.hk/en/API.html <br> Guide: https://www.censtatd.gov.hk/en/API_Guide.html <br> Trade IDDS: https://data.gov.hk/en-data/dataset/hk-censtatd-trade-idds-trade | Official HK re-export & distribution verification against EU/US/KR/JP mirror flows | Catalogued (`trade_hk_csd.yaml`) |
| **EU / Euro Area** | **ECB Data Portal SDMX 2.1 API** | **Keyless** SDMX REST | Overview: https://data.ecb.europa.eu/help/api/overview <br> Guide: https://www.ecb.europa.eu/stats/accessing-our-data/html/index.en.html | Official EUR/USD FX rates for converting Eurostat Comext values and EU macro context | **Catalogued** (`fx_ecb.yaml`, HTTP 200 verified) |
| **Germany** | **Destatis GENESIS-Online API** | Free account token | https://www.destatis.de/EN/Service/OpenData/api-webservice.html | Independent Germany trade, industrial production, and PPI verification against Eurostat `DE` | **Key saved** (`DE_GENESIS_API_TOKEN`) |
| **Netherlands** | **CBS StatLine Open Data OData API** | **Keyless** OData | Info: https://www.cbs.nl/en-gb/our-services/open-data/statline-as-open-data <br> Portal: https://opendata.cbs.nl/portal.html?_catalog=CBS&_la=en | Verify Netherlands port/re-export trade hub effects & semiconductor equipment context vs Eurostat `NL` | **Catalogued** (`macro_nl_cbs.yaml`, HTTP 200 verified) |
| **United Kingdom** | **UK HMRC Trade Tariff API** | **Keyless** REST/JSON | Hub: https://hub.trade-tariff.service.gov.uk/ <br> Docs: https://www.api.gov.uk/hmrc/gov-uk-trade-tariff-api/ | Commodity code lookups (`854232` subheadings), duty rates, and import/export control measures | **Catalogued** (`policy_uk_hmrc_tariff.yaml`, HTTP 200 verified) |
| **Malaysia** | **OpenDOSM Official Open API** | **Keyless** REST/JSON | Portal: https://developer.data.gov.my/ <br> Docs: https://developer.data.gov.my/static-api/opendosm | Malaysia trade & semiconductor/E&E manufacturing indices (major assembly/test/packaging hub) | **Catalogued** (`macro_my_opendosm.yaml`, HTTP 200 verified) |
| **Thailand** | **Bank of Thailand API Portal** | Free account + API key | Portal: https://portal.api.bot.or.th/ <br> Manual: https://portal.api.bot.or.th/manual | THB/USD FX, trade balance, and industrial indices for ASEAN verification | **Keys saved** (`BOT_STATISTICS_API_TOKEN`, `BOT_EXCHANGE_RATE_API_TOKEN`) |
| **India** | **MoSPI eSankhyiki & Commerce TRADESTAT** | Portal / Web tables *(note: legacy `api.data.gov.in` host changed in late 2026)* | MoSPI: https://esankhyiki.mospi.gov.in/ <br> TRADESTAT: https://tradestat.commerce.gov.in/ | Emerging electronics assembly/test & server demand cross-checks (pair with UN Comtrade `IND`) | Reference (Low–Med) |
| **Canada** | **Statistics Canada WDS / SDMX API** | **Keyless** JSON/SDMX | WDS: https://www.statcan.gc.ca/en/developers/wds <br> Hub: https://www.statcan.gc.ca/en/developers | North American trade & macro cross-checks alongside US data | **Catalogued** (`macro_ca_statcan.yaml`, HTTP 200 verified) |
| **Mexico** | **INEGI Indicator Bank API** | Free token | https://en.www.inegi.org.mx/servicios/api_indicadores.html | Electronics/server assembly trade & industrial indicators (nearshoring demand signal) | **Key saved** (`MX_INEGI_API_TOKEN`) |

*(Vietnam: monitor primarily via **UN Comtrade `VNM`** mirror flows — major Samsung/electronics assembly hub — until a stable public official REST API is confirmed.)*

---

## 4. Global Multilateral APIs (Mirror Checks & Macro Verification)

| Scope | API / Source | Auth / Cost | Signup / Docs Links | What It's Used For & Verification Role | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Global** | **UN Comtrade Developer Portal** | Free subscription key (higher quota than keyless preview) | Developer portal: https://comtradedeveloper.un.org/ <br> API portal: https://comtrade.un.org/en/api-portal | Multi-country HS `854232` bilateral trade including China, Taiwan, US, KR, JP, MY, SG, HK, TH, VN (higher throughput & full history pulls) | **Key saved** (`UN_COMTRADE_API_KEY`) *(local-only pending UNSD redistribution permission)* |
| **Global** | **WTO Timeseries API** | Free API key (up to 10,000 calls/hr) | https://apiportal.wto.org/ | Cross-verify annual merchandise trade aggregates, ICT goods shares, and bound/applied tariff profiles | **Key saved** (`WTO_API_KEY`) |
| **Global** | **OECD SDMX API** | **Keyless** SDMX REST | Guide: https://www.oecd.org/en/data/insights/data-explainers/2024/09/api.html <br> Explorer: https://data-explorer.oecd.org/ | Trade in Value Added (TiVA), business confidence, CLI leading indicators, and macro series | Ready (No key needed) |
| **Global** | **World Bank Indicators API v2 / Data360** | **Keyless** REST/JSON | v2 docs: https://datahelpdesk.worldbank.org/knowledgebase/articles/889392-about-the-indicators-api-documentation <br> Data360: https://data360.worldbank.org/en/api | Long-horizon GDP, electronics/high-tech export shares, macro normalization & deflators | Ready (No key needed) |
| **Global** | **IMF Data SDMX 2.1 / 3.0 API** | **Keyless** SDMX / JSON | IMF API: https://data.imf.org/en/Resource-Pages/IMF-API <br> DataMapper: https://www.imf.org/external/datamapper/api/help | Macro forecasts, FX, balance of payments, and global merchandise trade cross-checks | Ready (No key needed) |

---

## 5. Expanded Suggested Next Priority Roadmap

Rather than adding small countries one by one, prioritize work that **directly improves data accuracy, granularity (`DRAM` vs `NAND`), and cycle forecasting**:

### Priority A — Finish Adapters Using Keys You Already Have *(Zero new signups, highest immediate payoff)*
| Order | Source / Key | What To Build / Finish | Why It Matters | Effort / Impact |
| :--- | :--- | :--- | :--- | :--- |
| A1 | `US_CENSUS_API_KEY` | Wire live US Census HS10 pull (`2017-01` → latest) into history panel | Breaks US `854232` down into **DRAM vs Flash** & cross-checks EU/Comtrade mirrors | Medium / **Very High** |
| A2 | `JAPAN_ESTAT_APP_ID` | Wire Japan e-Stat trade pull (`2017-01` → latest) | Adds primary official JP customs series alongside UN Comtrade `JPN` | Medium / **High** |
| A3 | `JP_EDINET_API_KEY` + `KR_DART_API_KEY` + `SEC_USER_AGENT` | Expand disclosures pipeline (Kioxia, Samsung, SK hynix, Micron, WD/Sandisk, Hyperscaler CapEx) | Gives **company-level revenue, inventory days & CapEx** that customs data cannot see | Medium / **Very High** |

### Priority B — Keyless Quick Wins *(Zero signup, fast reliability & FX accuracy)*
| Order | Source | What To Pull | Why It Matters | Effort / Impact |
| :--- | :--- | :--- | :--- | :--- |
| B1 | **ECB Data Portal SDMX 2.1** | Monthly official EUR/USD FX series | Replaces static/approx conversion for all **800,747** Eurostat Comext rows | Low / **High** |
| B2 | **Bank of Japan Time-Series API** | JPY/USD FX, CGPI & TANKAN CAPEX | Normalizes Japan trade values & adds upstream CAPEX sentiment | Low / **Medium–High** |
| B3 | **SingStat Table Builder API** | SG electronics/semiconductor IIP & trade price indices | Tracks Micron/WD hub output & validates SG trade totals | Low / **Medium–High** |
| B4 | **Hong Kong C&SD API** | HK re-export & domestic export verification tables | Separates true HK demand from China/Asia re-export transit | Low / **Medium–High** |
| B5 | **OpenDOSM Malaysia** & **CBS Netherlands** | MY E&E production; NL port trade cross-checks | Detects OSAT & Rotterdam re-export distortions | Low / **Medium** |
| B6 | **Taiwan Open Data (`data.gov.tw`)** | Taiwan MOEA export orders & customs summaries | Leading signal for foundry/packaging/memory demand | Medium / **High** |

### Priority C — Remaining High-Value Free-Key Signups *(2 left; C1 & C4 saved!)*
| Order | Source / Key | What It Unlocks | Why It Matters | Effort / Impact |
| :--- | :--- | :--- | :--- | :--- |
| C1 | **UN Comtrade Free Subscription Key** *(+ `tradedata.go.kr` manual checks)* | Higher quota for full `2017–2026` Asia history pulls incl. **`KOR`** | **Saved (`UN_COMTRADE_API_KEY`)** — replaces `data.go.kr` and removes preview throttling | Done |
| C2 | **KOSIS Open API** | KR semiconductor production, shipment & **inventory** indices | Best public leading indicator of DRAM/NAND cycle bottoms & peaks | Low signup / **Very High** |
| C3 | **Bank of Korea ECOS** | KRW/USD FX & semiconductor export price index | Accurate KR trade normalization & pricing trend verification | Low signup / **High** |
| C4 | **USITC DataWeb API** | Independent US HS10 trade & HTS tariff rates | **Saved (`USITC_DATAWEB_API_KEY`, exp. 2027-01-12)** — second-source US Census audit | Done *(refresh before 2027-01-12)* |

### Priority D — High-Value Non-Trade Signal *(Beats adding 150 small countries)*
| Order | Dataset / Dimension | Why It Matters More Than Small-Country Trade |
| :--- | :--- | :--- |
| D1 | **Semiconductor Equipment Trade (`HS 8486`)** via Eurostat / US Census / e-Stat / Comtrade | Equipment imports into KR, TW, CN, JP, US, SG **lead future memory wafer capacity by 12–24 months** |
| D2 | **Mirror-Gap Reconciliation Report** (Exporter FOB vs Importer CIF) | Automatically flags re-export hubs (HK, SG, NL), misclassified flows, and data revisions across Tier 1 hubs |
| D3 | **WTO / OECD / IMF / World Bank Macro & Tariffs** | Annual structural checks, bound/applied tariffs, TiVA value-added, and GDP deflators for long-horizon context |

---

## 6. Compliance & Blocked Sources (Unchanged)

- **`trade_cn_gacc` (China Customs portal):** Remains **blocked** — no official public REST API or bulk CSV download; relies on session/anti-bot controls. Use **UN Comtrade** for China-reported trade data and partner mirror checks (`EU`, `US`, `JP`, `KR`, `TW`, `SG`, `HK`, `MY`).
- **`qual_x_api_v2` (X / Twitter):** Remains **blocked** (`handles: []`) pending paid official X API v2 access (`X_BEARER_TOKEN`). Do not scrape X.
- **`DRAMeXchange` / TrendForce commercial spot/contract pricing:** Remains **blocked** (paid/restricted license; no unauthorized scraping).
- **Third-party blogs (e.g., `moneyrecipe.blog`):** Useful for **human spot-checking/commentary**, but do **not** use as an automated primary ingestion source — secondary blogs lack SLA, formal API contracts, revision audit trails, and clear redistribution rights compared to official primary/multilateral sources (UN Comtrade `KOR`, `tradedata.go.kr`, BOK ECOS, KOSIS, and partner mirror customs).
- **UN Comtrade public redistribution:** Keep raw UN Comtrade preview artifacts local-only (excluded from public repo and Cloud Run) until written UNSD redistribution permission is confirmed.
- **Gate 1:** `config/app.yaml` (`gate_1_approved: false`, `live_ingestion_enabled: false`) remains unchanged until explicit maintainer sign-off.
