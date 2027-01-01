# Codebase Guide — Global Memory Industry Intelligence System

**Repository:** `sophicas/memory-research` (single branch: **`main`**)  
**Live Deployment:** Google Cloud Run — `memory-intel-dashboard` (`asia-southeast1`, `2Gi` RAM, `concurrency: 20`)  
**URL:** `https://memory-intel-dashboard-1072959718789.asia-southeast1.run.app`

---

## 1. High-Level Architecture

```
External Official APIs & Feeds (Eurostat, US Census, e-Stat, SEC, DART, EDINET, FRED, etc.)
        │
        ▼
src/memory_intel/ingestion/   →   src/memory_intel/normalization/   →   src/memory_intel/validation/
        │                                                                      │
        └──────────────────►  data/ (gitignored Parquet + JSON snapshots)  ◄───┘
                                        │
                                        ▼
                        src/memory_intel/api/app.py  (FastAPI + DuckDB)
                                        │
                                        ▼
                        frontend/dist/  (React + TypeScript + Vite + ECharts)
```

- **Backend:** Python 3.12+ / FastAPI / DuckDB over local Parquet history & JSON snapshots (`uvicorn memory_intel.api.app:app --app-dir src`).
- **Frontend:** React 18, TypeScript, Tailwind CSS, Vite, `echarts/core` (tree-shaken), Canvas2D orthographic `Globe3D` (Natural Earth 1:50m GeoJSON), and `flag-icons` SVGs.
- **Data Isolation:** Runtime datasets (`data/`, `backups/`), credentials (`.env`), and restricted UN Comtrade vintages files (`data/asia/`) are **gitignored** and never committed to GitHub.

---

## 2. Directory Structure

| Path | Purpose |
| :--- | :--- |
| `src/memory_intel/api/` | FastAPI server (`app.py`), LRU caches, history/trade/mirror/evidence/context/export endpoints |
| `src/memory_intel/ingestion/adapters/` | Official source adapters (trade, FX, filings, macro, policy, keyless candidate adapters) |
| `src/memory_intel/normalization/` | Canonical USD conversion, ISO/ADM0_A3 economy mapping, unit validation |
| `src/memory_intel/derived/` | Derived metrics, `resolve_disjoint_rows()` anti-double-counting, product breakdown |
| `src/memory_intel/mirror/` | Strict bilateral mirror-trade comparison (FOB vs CIF, ≥10% flag threshold) |
| `src/memory_intel/orchestration/` | Snapshot builders, history/context/policy refresh runners |
| `src/memory_intel/validation/` | 21 automated validation rules & quarantine handling |
| `src/memory_intel/snapshots/` | SHA-256 manifest snapshots & active-version pointers |
| `src/memory_intel/backups/` | Local snapshot backup utilities |
| `config/app.yaml` | App & governance flags (official APIs enabled locally, refresh disabled on Cloud Run) |
| `config/sources/` | 27-field source catalogue YAMLs + 16-item rights checklists |
| `config/supply_chain/fab_clusters.yaml` | Coordinates for 16 semiconductor fab clusters |
| `config/modules/` | Deferred post-V1 module registry |
| `schemas/` | JSON Schemas validating observations, manifests, source catalogues, rights checklists |
| `scripts/` | CLI (`cli.py`, `mirror-audit`), Cloud Run bundle builder (`prepare_cloud_run_bundle.py`), refresh scripts |
| `frontend/src/` | Active React SPA (pages, components, i18n, helpers, types) |
| `frontend/dist/` | Built production static bundle served directly by FastAPI |
| `tests/` | Full pytest regression, schema, config, adapter, API, and Cloud Run bundle test suite |
| `docs/` | Governance, methodology, coverage audits, API directory, and this guide |

---

## 3. Frontend Routes, Pages & Key Components

### Active Routes (`frontend/src/App.tsx`)
| Route | Page File | Purpose |
| :--- | :--- | :--- |
| `/` | `OverviewPage.tsx` | Executive overview, 3D Globe (with Table view), monthly trend, HS6 unit values (`USD/kg`), product breakdown, reporter rankings, and **`CountryPairExplorer`** |
| `/trade` | `TradePage.tsx` | Filterable trade table (configurable rows per page `25–500`), **Comparison** overlay (`Line`/`Area`/`Stacked Bar`/`Index=100`), **Corridor Matrix Heatmap** with searchable country dropdowns, Composition & HHI |
| `/industry` | `IndustryPage.tsx` | Memory mix by source and direction, cycle indicators, issuer financials and event citations |
| `/mirror` | `MirrorPage.tsx` | **`Trade Data Verification`** — clickable discrepancy cards (`Large Gap ≥10%`, `FOB/CIF Band 2–10%`, `Close Match <2%`, `Missing Counterpart`), rows-per-page selector, CSV/JSON download |
| `/evidence` | `EvidencePage.tsx` | **`Data Sources & Downloads`** — dataset processing summary, permissible CSV/JSON export links, source catalogue & rights inspection |
| `/methodology` | `MethodologyPage.tsx` | Formulas, integrity guards, validation rules, and searchable EN ↔ ZH-CN glossary |
| `/operator` | `OperatorPage.tsx` | Pipeline status, snapshots & quarantine admin (accessed via subtle header gear icon) |
| `/history`, `/briefing` | Redirect → `/` | Consolidated into Overview / removed from primary nav |

### Key Shared Components (`frontend/src/components/`)
- **`Globe3D.tsx`** — Dark-navy Canvas2D orthographic globe with smooth zoom/focus, flat continuous directional arrows, and 6-tier stepped USD `TradeLegend`.
- **`WorldMap.tsx`** — Wrapper managing GeoJSON loading, filters, route lenses, and switching between **`Globe3D`** and **`Table`** views (the old ECharts 2D map view was removed in `670c5b4`).
- **`CorridorHistory.tsx`** — Corridor breakdown card on map selection (click chart or pick month to pin; `Full period` unlocks hover).
- **`CountryPairExplorer.tsx`** — Full-name + flag + ISO code country-pair explorer (`2017–2026`), **`In / Out / Both (Gap)`** flow toggle, **`Line / Area / Bar`** switcher, and dual **Export & Import Top Partner Share** breakdowns.
- **`SearchableCountrySelect.tsx`** — Reusable searchable multi-select country dropdown with flag emojis and EN/ZH names.
- **`Layout.tsx`** — Primary header nav, Gate 1 badge, EN/ZH toggle, subtle Operator gear icon, and responsive mobile menu.
- **`lib/countryLabels.ts`** — `Intl.DisplayNames`-backed ISO-2 names, flag emoji converter, and HS6 product labels.

---

## 4. Key Backend API Endpoints (`src/memory_intel/api/app.py`)

| Endpoint | Purpose |
| :--- | :--- |
| `GET /api/health` | Active snapshot ID, data label, Gate 1 status |
| `GET /api/overview` | Snapshot-level overview aggregates |
| `GET /api/overview/history` | DuckDB-backed historical overview (`2017-01` → latest) + per-corridor detail (`?corridor=FRA-KOR`) |
| `GET /api/history` | Reporter/partner monthly series & top partner breakdown (`?reporter=NL&hs6=854232&flow=import`) |
| `GET /api/trade/history` | Paginated historical trade explorer rows, rankings, comparison series, corridor matrix, HHI |
| `GET /api/mirror` | Bilateral mirror pairs, discrepancy percentages & compatibility status |
| `GET /api/evidence` | Source catalogue, qualitative sources & discovery leads |
| `GET /api/context` | Macro series, company financials/CapEx & policy timeline |
| `GET /api/exports/csv`, `/api/exports/json` | Permissible dataset downloads (streaming JSON) |
| `GET /api/operator/quarantine` | Paginated quarantine / validation queue |

---

## 5. Local Development & Testing

```bash
# Backend tests
pytest -q

# Frontend type-check & build
cd frontend
npx tsc --noEmit && npm run build

# Run local API + built UI
python3 -m uvicorn memory_intel.api.app:app --app-dir src --host 0.0.0.0 --port 8080
```

### Monthly history and local research

`scripts/cli.py refresh-history --allow-live --start-year 2010` builds the HS6 panel. The default start year comes from `config/app.yaml`. Use `--cn8` for the separate 2022-onward Eurostat subtype series. The API retains each reporting source and valuation. A national declaration takes priority over UN Comtrade on the same reporter, partner, month, HS6 and direction. Exporter declarations, including zero, take priority over reverse import mirrors. Equipment and processing codes require explicit selection on the overview.

The national job defaults to US Census and Japan e-Stat. Use a new `--vintage vYYYYMMDD_HHMMSS --seed-active` to copy the active national files once. Reuse that name for successive `--start YYYY-MM --end YYYY-MM` slices. Completed months are skipped after a Parquet row-count check. Only one writer should use a given stage at a time. Example for the first slice follows.

```bash
python3 scripts/refresh_national.py --allow-live --reporters US JP --vintage "$V" --seed-active --start 2022-01 --end 2022-12
```

Each month checkpoints its manifest after all product requests complete. US requests use three concurrent workers by default with staggered starts. Set `--census-workers 1` for serial requests. Review excluded rows and missing months before adding `--promote` on the final slice. Promotion checks for imports and exports per requested reporter and replaces the national pointer. An active vintage cannot be edited. Restart the API after promotion.

Use Comtrade for **HK and SG bilateral history** on loopback. The separate `--reporters HK` diagnostic saves World totals outside the panel. It cannot be promoted. The optional `--reporters SG --max-pages 8` diagnostic stops before a ninth page, without checkpointing a truncated month. Re-exports stay separate.

Japan uses distinct [export](https://www.customs.go.jp/yusyutu/2026_01_01/data/j_85.htm) and [import](https://www.customs.go.jp/tariff/2026_04_01/data/j_85.htm) schedules. The API resolves existing Japanese subcodes at read time. Export suffix 100 describes mounting status only. Other RAM cannot support an SRAM estimate. Generic Flash cannot support a NAND estimate. [TPEx monthly revenue](https://data.gov.tw/dataset/56510) supplies Phison 8299 in thousands of TWD.

### Taiwan reference checks

Use manually downloaded [International Trade Administration commodity definitions](https://data.gov.tw/dataset/5971) and [Customs Administration national totals](https://data.gov.tw/dataset/6053). Preserve the source CSV under the ignored data directory. These checks do not access GA30 or change an active vintage.

```sh
python scripts/audit_taiwan.py 5971 data/raw/trade_tw_customs/5971.csv
python scripts/audit_taiwan.py 6053 data/raw/trade_tw_customs/6053.csv
```

The default accepts UTF-8 with or without BOM. Use `--encoding cp950` for a confirmed CP950 file. Each JSON report identifies the publisher, source link, OGDL licence and file digest. Preserve those fields when retaining a report.

- Dataset 5971 lists definitions for HS 854232 and 852351, including historical entries, with inclusive validity dates. The script checks for six 11-digit DRAM and SRAM codes listed together in the [30 October 2023 Gazette, entries 387–392](https://gazette.nat.gov.tw/EG_FileManager/eguploadpub/eg029204/ch04/type3/gov31/num14/images/Eg01.pdf#page=39). Missing codes on that date return exit code 1 for review. Presence alone does not verify the description or establish coverage for other dates. Check the names against the [Customs 10-digit list](https://portal.sw.nat.gov.tw/APGQ/Download?fileName=note_10_E.pdf#page=289) before use. No values are assigned to these definitions.
- Dataset 6053 covers all goods and all destinations. Its thousand-TWD values are converted to individual TWD for reconciliation only. Check exports against domestic exports plus re-exports, imports against imports excluding re-imports plus re-imports, and the balance against exports less imports. Any residual, missing component or interior month gap returns exit code 1 for review. A rounding residual alone does not establish an error.
- Neither file establishes bilateral memory trade. The general Taiwan adapter rejects unverified production rows. Synthetic fixtures remain available for tests. Verify a separate bilateral source and its rights before building a panel.

`scripts/refresh_asia.py --include-china` stages subscription observations under `data/asia`. Each monthly flow and commodity is reconciled against the World row within 1%. Other Asia, nes and confidential amounts are in `flagged.parquet` and never mapped to Taiwan. Use `scripts/audit_ingest.py --vintage VINTAGE` to repeat the audit. Unmatched means no opposite-flow declaration for the same product, month and reversed pair. Same-revision matches do not establish equivalent valuation. A missing company or empty requested reporter fails the standalone audit. `scripts/serve_local_preview.py --vintage VINTAGE` serves the research overlay on loopback only. Never publish its outputs.

`GET /api/industry/mix` returns HS 854232 subcodes and separate export proxies. `GET /api/context` supplies monthly indicators, filing metrics, policy, news citations and nearby hazards. The risk screen uses magnitude 4.5, daily precipitation of 100 mm or maximum wind of 90 km/h as investigation thresholds. They are not evidence of lost capacity. Quarterly flow facts exclude cumulative interim amounts. Calculated free cash flow uses operating cash flow less capital expenditure. The debt measure covers noncurrent long-term debt.

### Cloud Run Bundle & Deploy

The builder recomputes USD coverage across the active context and disclosure
records. It stops before creating the output if any monetary fact lacks a
finite USD comparison. New contexts with embedded rates need no extra file.
For older snapshots, the builder preserves the approved data/financial_fx.json
if present. To supply the file externally, use `--financial-fx` or set
`MEMORY_FINANCIAL_FX` before staging. For production 00045, use the checked
reference below while the artifact remains available.

```bash
FX_DIR=$(mktemp -d)
gh run download 53169513428 --repo sophicas/memory-research --name financial-fx --dir "$FX_DIR"
export MEMORY_FINANCIAL_FX="$FX_DIR/financial_fx.json"
```

The builder checks the SHA-256 pin before copying the file. An expired
artifact can be replaced by a retained copy with the same digest. A later
reference needs a new coverage review and digest update. Keep the original
production data and rollback bundle unchanged.

```bash
python3 scripts/prepare_cloud_run_bundle.py --output /tmp/memory-intel-cloudrun-bundle-ui
# Ensure vendor/ contains Linux Python 3.13 wheels before --no-build deploy
gcloud alpha run deploy memory-intel-dashboard \
  --source /tmp/memory-intel-cloudrun-bundle-ui \
  --region asia-southeast1 \
  --base-image=python313 --no-build --run-upload \
  --memory=2Gi --cpu=1 --concurrency=20 \
  --allow-unauthenticated \
  --set-env-vars=PYTHONPATH=./vendor:. --quiet
```

`prepare_cloud_run_bundle.py` writes a root-anchored `.gcloudignore` excluding `.git/`, `.env*`, `node_modules/`, `/data/raw/`, `/data/backups/`, and `/data/asia/` (restricted UN Comtrade vintages).

---

## 6. Configured Credentials (Names Only — Zero Secret Values)

Stored only in gitignored `.env` (`chmod 600`) and encrypted **GitHub Actions Repository Secrets** (`sophicas/memory-research`):

`BEA_API_KEY`, `BLS_API_KEY`, `BOT_EXCHANGE_RATE_API_TOKEN`, `BOT_STATISTICS_API_TOKEN`, `DE_GENESIS_API_TOKEN`, `EIA_API_KEY`, `FINNHUB_API_KEY`, `FRED_API_KEY`, `GNEWS_API_KEY`, `JAPAN_ESTAT_APP_ID`, `JP_EDINET_API_KEY`, `KR_DART_API_KEY`, `MARKETAUX_API_KEY`, `MX_INEGI_API_TOKEN`, `SEC_USER_AGENT`, `UN_COMTRADE_API_KEY`, `USITC_DATAWEB_API_KEY` *(expires 2027-01-12)*, `US_CENSUS_API_KEY`, `WTO_API_KEY`.

### Preparing deployment data on GitHub Actions

The manual `data.yml` workflow runs on main. It requires the Census, e-Stat,
SEC, DART, EDINET, FRED and dedicated MEMORY_ARTIFACT_KEY secrets. It never
requests Comtrade credentials. Keep the corresponding 64-character random
hex encryption key in a private file outside the deployment checkout, mode
0600. Transfer it through an approved private channel once. Never paste it
into a command line, issue or run input.

```bash
gh workflow run data.yml --ref main -f mode=smoke -f end=2026-10
gh workflow run data.yml --ref main -f mode=release -f end=2026-10
```

Smoke checks a single month without uploading data. Release defaults to January 2022. Use `-f start=2013-01` to request US history from 2013 and Japan from 2017. A release checks every applicable month for each reporter separately, refreshes financial context, policy and disclosures,
and checks coverage. The last supported Japanese table year is 2026.
For a retry, append `-f resume=RUN_ID` using a prior encrypted checkpoint or
release. Reuse only runs fully contained in the requested period. The staged folder receives a new vintage on resume. A hard runner
timeout can prevent checkpoint upload. Omit resume to regenerate all months.
Only encrypted archives are uploaded, with 30-day retention. The deployment
host retains the existing EU history, CN8, snapshot and Python vendor baseline.
Updates to those inputs are outside this workflow.

On the populated deployment host, use a successful release run at the checked
out main commit. The staging script uses gh, GnuPG, the existing Python
environment, and the private file at `$HOME/.memory-research-artifact-key`
(or MEMORY_KEY_FILE). It builds a disposable directory without updating the
VM's active data pointers. Use that directory as the Cloud Run source. Keep
a private copy of the encrypted release for rollback beyond artifact expiry.

```bash
set -euo pipefail
git pull --ff-only origin main
source .venv/bin/activate
BUNDLE=$(bash scripts/stage_release.sh "$RUN_ID")
test -f "$BUNDLE/data/national/active.txt"
```


### Globe and bilateral coverage

The monthly chart keeps the first selected endpoint above the baseline. Direct
arc selection uses ascending ISO-3 order. Net and gross are unavailable when
either direction lacks a product in the observed basket. The exporter takes
precedence even at zero. Importer-only rows are labelled as mirrors.

The history corridor response includes `coverage` for the requested product
filter across all loaded dates. Each row describes one reporter, flow, product,
source and revision. Reporter spans include all partners. Pair spans and month
counts refer only to the requested partner. An observed span can have gaps.
Small economy markers use the projected land area and the current filtered
reporter or partner evidence. Point-only anchors use the
[Google country coordinates](https://developers.google.com/public-data/docs/canonical/countries_csv).

Run `python scripts/audit_pairs.py --root data` against active HS6 and/or national
panels. This offline inventory uses the configured economy universe, excludes
self-pairs and counts all seven products separately. Under the ignored audit
directory it writes a directed pair/product index, sparse monthly observations,
a reporter calendar and a coverage summary. Join the two directions to inspect
all four possible declarations. A missing month has unknown value. Compare
the reporter calendar with publication evidence before diagnosing a missing
download. Counts of zero observed months do not establish zero trade.
The inventory reports unknown country codes surviving panel validation and
exits unsuccessfully when they occur. Keep audit outputs out of public bundles.

### Collected coverage API

The read-only routes under `/api/coverage/` take one HS6 code (default
`854232`). The scope is the active panel. Dates measure observations in
that panel and say nothing about the earliest possible official publication.

* `summary` counts observed directed pairs and reporting economies.
* `countries` lists reporter, flow, source and classification spans.
* `matrix?origin=DE&offset=0&limit=50` pages through ISO2 pairs in code
  order. Omit origin for all economies. The maximum page size is 500.
* `pair?origin=DE&destination=US` includes every calendar month in the
  loaded history, even if the selected product has no rows. Activity flags
  describe exports or imports with any partner for that product. Direct
  declarations take precedence, including explicit zero. Reverse the two
  ISO2 parameters to check the opposite flow.
* `gaps` accepts the same pair and lists missing sides, classification
  mismatches and unequal same-revision amounts. Import minus export is a
  raw USD difference. Check valuation and timing before inferring an error.
* `revisions` groups observations by HS revision and source. Vintage
  identifiers distinguish releases. These counts do not track restatements
  between vintages.

### Corridor calendar and comparability

The corridor response includes the requested HS6 codes in `products`. Its
`periods` array enumerates the inclusive calendar, even for months without
declarations. The sparse `rows` array retains reported zeros. A month counts
as comparable when the selected evidence covers every product in both
directions with one known HS revision. Evidence can include mirror fills.
A partial bar represents only the products with observations.

The corridor's longest-history control uses the earliest and latest pair
observations across selected products. It leaves the globe's dates unchanged.
Full-period product detail separates HS revisions. A revision break interrupts
the net line and suppresses a combined net and mirror percentage. For a
single revision, the mirror comparison uses only exporter and importer
declarations with matching known revisions. These checks do not harmonize
valuation bases.

### Expanding Japan beyond memory ICs

The default Japan request remains HS 854232 for compatibility with existing
vintages. Select `jp_all_products=true` in the data workflow to batch the
seven HS6 groups into the existing e-Stat commodity dimension. In smoke mode
this checks Japan alone, using the last selected month for each distinct
export/import table pair. For example, the following checks December 2020,
December 2025 and October 2026.

```bash
gh workflow run data.yml --ref main -f mode=smoke -f start=2017-01 -f end=2026-10 -f jp_all_products=true
```

For an expanded release, use the same switch with `mode=release` and the
full requested national window. An encrypted checkpoint supplied with
`resume` retains verified US panels. Japan months without all seven codes in
both directions are fetched again. Missing product codes in the source
metadata or missing flows after normalization stop the expanded release for
review. They do not establish zero trade. Existing active files are untouched.
The equivalent offline orchestration flag is `--jp-all-products` on
`scripts/refresh_national.py` with a staged vintage. Live pulls require
the official API authorization and the explicit live flag.

### Investigating gaps after a pair audit

`scripts/audit_pairs.py` checks both declarations for each directed pair,
HS6 and calendar month between the first and last loaded observations.
The universe uses the configured ISO2 roster throughout and includes periods
before some entities reported separately. Treat it as an inventory of what
the dashboard can display. Historical eligibility and official publication
still require source evidence.

Under the private audit folder, use the following files together.

* `declaration_calendar.parquet` partitions every month, product and flow into
  reported, partner absent and reporter absent. Reported zeros are a subset
  of reported values. The three counts must sum to N × (N − 1).
* `bilateral_coverage.parquet` counts the same categories by directed pair
  and product. These totals are independently checked against the calendar.
* `observations.parquet` retains each nonempty pair month. For an absent
  side, look up the exact month, product, flow and reporting economy in
  `reporter_calendar.parquet`. An entry means other partners were observed
  (`partner_absent`). Otherwise the reporter has no loaded declaration for
  that combination (`reporter_absent`). Both amounts remain unknown.
  The coverage pair endpoint returns these statuses independently for
  exports and imports, including when neither side reported.
* `review_signals.parquet` includes one-sided observations, incompatible or
  unknown revisions and same-revision dollar differences over the configured
  symmetric percentage threshold. Compare 200 × |X − M| / (|X| + |M|).
  Two zeros give an undefined percentage. Different valuation bases are
  marked separately. Timing and re-export explanations require investigation.
* `review_queue.parquet` ranks up to 25 cases per HS6 and comparison category.
  Same-revision cases rank by absolute dollar gap. Other cases rank by the
  larger available amount, which is an exposure measure. Never sum these
  amounts as missing trade.
* `review_context.parquet` lists both declarations for the preceding, flagged
  and following calendar months. Each row keeps its own source, HS revision
  and valuation. A null amount means no observation in this audit. Where
  active CN8 or national detail exists, the leading native code and its share refer only
  to that declaration. Overlapping windows repeat observations. Do not add
  them together or infer timing effects from adjacent values alone.

National workflow builds check every staged panel against the expected
month set and compare the number of declarations surviving normalization
with the manifest before release. An unexpected file, unresolved geography
or a lost declaration stops the build. Mirror investigation signals alone
do not establish a source error. No private queue is added to release data.

### US and Japan World totals

New national checkpoints retain `world_checks` in each monthly manifest
entry. The comparison uses native currency and the same reporter, month,
flow, HS6, source and valuation. Explicit World totals take precedence over
their national subcodes. If only subcodes exist, all observed bilateral
child codes must be represented before the World sum is used. Regions,
unresolved partners and unverified residual codes never enter this sum.

A difference above 1% or nonzero bilateral trade against an explicit World
zero blocks the new checkpoint. Two reported zeros match without computing
a percentage. An absent total or incomplete set of World subcodes leaves
the comparison unverifiable. Historical checkpoints without retained World
evidence are labelled `legacy_unverified`. Neither kind counts as verified.
The release audit rechecks the retained bilateral amounts against Parquet.

### Exploring coverage in the dashboard

Open **Data Sources & Downloads → Coverage**. Select one HS6 product and
search for either economy by localized name or ISO2 code. The matrix supports
both `origin` and `destination` filters and excludes self-pairs. **Reverse**
checks the opposite flow. The denominator is the entire loaded calendar.
A month with both declarations counts once toward observed months. The
reporter history table shows the latest loaded dates by source and revision,
without claiming that a later official publication is unavailable.

Choose a route to inspect monthly declaration amounts, valuations and
source identifiers. **Review only** includes one-sided and absent months,
unknown or incompatible revisions and gaps above the configured symmetric
threshold. A dash denotes an undefined comparison, including two zeros.
JSON exports contain the current matrix page or every month of the
selected direction. Restricted local previews disable both exports.

### Comparing national releases and financial revisions

To compare two extracted dashboard data roots offline, run
`python scripts/compare_releases.py <previous-data-root> <current-data-root>`.
Each root needs the active national and context pointers and their associated
files. A new private folder under `data/audit/revisions/` holds the summary,
HS6 and native-code Parquet changes, and separate financial and disclosure
changes in JSON Lines. Financial records with a changed scope have no
numerical delta. Refilings and changed supporting evidence with unchanged
amounts are flagged separately.

The disclosure comparison reads each available disclosures/active.json.
It matches issuer ID, basis, dates and metric, then checks currency, source,
scope and units before computing a delta. The summary distinguishes retained
Taiwan records from a new TPEx response and reports the latest Phison month.
The offline command and staged candidate check reject lost Taiwan records,
changed reporting bases, regressed source dates and corrections without the
prior value in the revision chain. The weekly historical comparison reports
such losses for review because the pinned archives predate retention.
Absent manifests on both sides provide no coverage evidence. Malformed
manifests or ambiguous records fail validation.

The weekly job restores the pinned Japanese extension from artifact
18395829438, checks the archive digest and each shard, and stages a fresh
national tree alongside a copy of the verified EU HS6 archive. The original
inputs stay separate. The first 120 Japanese months (2007–2016) require
HS 854232 in both directions. All 119 months from January 2017 through
November 2026 require seven products in each direction. The earlier checks
use archived declarations and do not imply a fresh e-Stat World comparison.
Two verified CN8 archives supply 144 months of detail through December 2021.
The weekly comparison checks the 733,292 detail rows against 216,435 HS6
declarations by month, reporter, partner and flow, excluding historical AN.
CN8 from 2022 onward still needs the corresponding production archive.

### Company comparisons in nominal USD

The financial table displays USD. Expanded evidence retains filing units.
The context refresh stores daily Federal Reserve Board H.10 quotes retrieved
via the Federal Reserve Bank of St. Louis [FRED](https://fred.stlouisfed.org/)
series [DEXKOUS](https://fred.stlouisfed.org/series/DEXKOUS),
[DEXTAUS](https://fred.stlouisfed.org/series/DEXTAUS),
[DEXJPUS](https://fred.stlouisfed.org/series/DEXJPUS) and
[DEXUSEU](https://fred.stlouisfed.org/series/DEXUSEU). Invert the first
three daily quotes before averaging. EUR is already USD per euro.

Multiply flows by the mean available USD per currency unit over the fiscal
period. Use explicit filing dates when provided. Otherwise use the stated
month, calendar YTD, or three or twelve months ending at the reported month
end. Balance sheet items use the last quote within the closing month, at
most four days before period end. A flow series must also start within four
days of the period start and have no gap over five days. Missing FX leaves
the USD comparison unavailable. A reported zero stays zero. Ratios and
inventory days are calculated in original units.

The manual financial-fx.yml workflow creates a local reference file for
older snapshots. Place financial_fx.json at the root of the local data
directory. Embedded context rates take precedence. No API request triggers
a network rate lookup.

Taiwan income statements use the same parser in both context and disclosures.
TWSE amounts in thousands become TWD once. Q1–Q3 remain cumulative and Q4
is annual. The API and release comparison normalize the older 旺宏, 華邦電 and
南亞科 revenue rows in memory. Equivalent records share one display entry.
Different values, scopes, currencies or reporting periods remain separate.
The exchange output date identifies a snapshot and may differ from the
original announcement date. Phison stays on the TPEx feed.

National matches require the same month, reporter, partner, flow and product.
A new historical observation is an addition. A missing observation is a
removal even if its earlier amount was zero. Changes in source, classification,
valuation or currency suppress the dollar delta. The comparison distinguishes
a revised native amount from a USD conversion change exceeding half a cent
with unchanged native value. Read the panel and detail reports separately
because they describe overlapping trade.

Financial metrics match on source, company, start and end period, metric,
basis and unit. An absent financial row, a withdrawn value and a reported
zero are distinct. Financial changes require review since rolling source
windows can expire. There is no automatic inference of a restatement.

A release resumed from a completed dashboard artifact compares with that
artifact before activating the national pointer. Missing national observations
or ambiguous keys stop release creation. A partial checkpoint has no complete
comparison baseline. In that case compare with the last accepted release
separately before deployment. The workflow logs aggregate counts only and
does not put private change files in the public bundle. Use the offline
command for persistent, row-level review.

### Phison monthly disclosures

The issuer identifier is `8299` on the TPEx market. The disclosure refresh
uses [TPEx OpenAPI](https://www.tpex.org.tw/openapi/) first, followed by
the original CSV published in [Taiwan dataset 56510](https://data.gov.tw/dataset/56510)
when JSON is unavailable or lacks a usable issuer record. A duplicate
issuer stops the lookup. A mainboard row cannot supply the OTC observation.
A reported zero is valid. The monthly figure is scaled from thousands of
Taiwan dollars to TWD and remains separate from cumulative and quarterly
accounts. The selected record retains its own source URL. Coverage stores
the outcome of each attempted format, even when neither yields a record.

Run `gh workflow run tpex.yml --ref main` for a keyless check from GitHub
Actions. The check records issuer, period, format status and unit only. It
does not promote a vintage or publish the source payload.

### Monitoring publication changes

`publications.yml` checks seven separate HS6 series daily at 01:15 UTC for the last four
completed months and Sundays at 03:30 UTC for twelve. Run manually with
`gh workflow run publications.yml --ref main` or add `-f weekly=true`.
The check uses Eurostat Comext for all 27 EU reporters, US Census HTS10
and Schedule B, and Japanese e-Stat nine-digit declarations. It tracks
854232, 852351, 847330, 848620, 848690, 847150 and 847180 independently.
Equipment and server proxies never contribute to IC totals. Each comparison
uses native currency and groups by reporter, flow, product and month.
Counts include source aggregates and serve only as publication evidence.

The Actions summary shows the latest observed imports and exports for each
source and product, change counts and any Japanese table gaps. Japanese
release notes describe the status at the cited publication date. A revised
value alone cannot establish finality. Years without a verified table
are excluded from comparison and retain their prior state until expiry.

The `publication-watch` artifact contains counts and SHA-256 digests in
`state.json` and an issue list in `report.json`. First observations establish
a baseline. The original `reporter/flow/month` keys identify 854232.
Other products use `hs6/reporter/flow/month`. A new observation replaces a previously empty slot. A revised
digest requires investigation, including any change in partners. Missing
observations do not imply zero. A lost slot or unavailable source fails the
check and the next run uses the last successful baseline. An initial empty
response for a single month can reflect publication lag. The latest observed
month may cover only some reporters. Review new and revised slots before
running the corresponding backfill. This check does not promote vintages,
replace the full pair audit or deploy.

### Investigating EU reporting gaps

After each successful publication watch, `comext-gaps.yml` rechecks missing EU
reporter months using narrower queries and a separate JSON-stat decoder.
Run manually with `gh workflow run comext-gaps.yml --ref main -f watch_run=RUN_ID`.
In `comext-gaps.json`, `no_reporting_control` means the comparison has no
observations from any EU reporter for that month, flow and product.
`source_empty` requires a matching control reporter and no returned value.
Neither status establishes zero trade.

For controlled gaps, `eu_mirror` lists the other 26 EU reporters by outcome.
A missing export is compared with imports naming that economy, and vice versa.
Positive and explicit zero reports are separate. A missing partner within an
observed reporter differs from a reporter with no observations. Each mirror
query has a response digest and each reporter is compared with the publication
watch. Changed comparisons, ambiguous Greek aliases, control mismatches and
unexpected direct observations fail the review. Mirror evidence is limited to
EU reporters and never overwrites the original gap or enters totals here.

### Financial revisions and context candidates

`financials.yml` runs daily at 01:15 UTC. Its `financial-watch` artifact
compares SEC values, filing accessions and supporting evidence independently.
The first run after the history expansion refreshes legacy HTTP validators.
Use a successful run from the expanded parser for candidate staging.

For each supported concept, currency, form and fiscal interval, the parser
retains all qualifying periods returned by Company Facts. The latest filing
supplies the analytical value. Expand an issuer in Industry to inspect earlier
filings, SEC filing dates, forms and accounting tags. These dates refer to
the filings available in the source and may follow earnings announcements.
Prior disclosures never enter totals or carry over to calculated metrics.
A changed accession with the same value counts as a refiling. The watch
reports evidence changes separately when the latest value and accession
are unchanged. A changed comparative figure alone cannot establish a formal
restatement. Check amendments and financial statement notes before drawing
that conclusion.

For SEC operating cash flow and capital expenditure, a reported standalone
quarter takes precedence. With no such figure, subtract adjacent cumulative
Q1, Q2, Q3 or full-year values with the same fiscal year and start, unit,
issuer and concept. Both filings must have dated, stable amounts. A changed
comparative, ambiguous interval, negative implied CapEx or unmatched
quarter leaves a gap. Standalone intervals span 84–98 days. Calculated
quarters expose both inputs in Industry. Quarterly FCF requires matching
filing chains for cash flow and CapEx. A new watch is required before
staging because older snapshots lack the input digests.

Missing observations fail the watch. Staging also rejects lost accessions
from previously tracked filing histories. Legacy snapshots without filing
history retain the old out-of-window preservation rule. Review stale revenue
dates and unexplained losses before staging.

After reviewing a successful run on main, use
`gh workflow run context-candidate.yml --ref main -f watch_run=RUN_ID`.
This workflow checks fresh SEC facts against the selected comparison and
the pinned accepted context in run 52886202677. It retains non-SEC data and
older fiscal periods with their original provenance. A changed candidate
produces an encrypted `verified-context` artifact. No candidate is generated
for an unchanged comparison against the accepted snapshot. Update the pinned
archive, digest and member path together when the accepted baseline changes.
Only Antigravity deploys candidates.

### Issuer-specific SEC comparisons

Amazon’s [annual cash flow statement](https://www.sec.gov/Archives/edgar/data/1018724/000101872426000004/amzn-20251231.htm)
shows gross property and equipment purchases separately from sale proceeds
and incentives. Only Amazon can use PaymentsToAcquireProductiveAssets as a
fallback for that line. The dashboard subtracts gross purchases in its FCF
calculation. Amazon uses net purchases in its own reconciliation. Check the
reported quarterly and annual amounts before accepting a new vintage.
Do not apply the same mapping to other issuers without verifying their
cash flow statements. Never subtract cumulative values across a tag change.

ASML accepts legacy SalesRevenueNet and Revenues in EUR on Form 20-F.
Check against total net sales in the [2017 filing](https://www.sec.gov/Archives/edgar/data/937966/000093796618000007/a2017integratedreportbased.htm).
Both issuer rules reject conflicting duplicate values within an accession.
Prior accessions remain available for review.

The watch report includes coverage by issuer, frequency and metric. Inspect
latest dates, age, matched counts and missing revenue intervals. A matched
latest period may still have historical gaps. Flow dates must match both
ends. Balance sheet dates match only the end. The age warnings use the same
annual and quarterly review thresholds as the issuer watch. Missing values
have unknown age. These are coverage indicators, not publication deadlines.
Legacy comparison snapshots require a new successful watch before staging.

### Equipment spending and filing checks

[Lam Research's 2026 Form 10-K](https://www.sec.gov/Archives/edgar/data/707549/000070754926000037/lrcx-20260628.htm)
combines capital expenditure and intangible assets. Keep this broader measure
and the cash left after it in separate series. They do not fill equipment-only
CapEx, FCF or intensity gaps. Applied Materials uses ordinary CapEx. Match
each fiscal quarter to the cash flow statement and subtract consecutive
cumulative amounts only under the existing date and concept checks.

Run `python scripts/reconcile_financials.py CONTEXT.json CONTROLS.csv`
against a local candidate. The CSV header is
`company,source,basis,metric,start,period,unit,scope,expected,precision,reference`.
Use exact ISO dates, source labels, nominal amounts and the original HTTPS
filing link. Set precision to the reporting increment in nominal units
(1000000 for amounts rounded to millions, 0 for exact values). Differences
up to half that increment are within rounding tolerance. For differences
between rounded totals, allow for both rounding errors. The script exits
nonzero for missing, ambiguous, unverified or mismatching controls. A match
only establishes numerical agreement within that scope. Review accounting
tags, amendments, cash definitions and the source documents independently.
Keep local control files and results outside Git.

### Taiwan exchange disclosure history

The disclosure refresh merges TWSE and TPEx observations with the existing
active manifest and can recover missing periods from an accepted data root
via `--baseline`. The release workflow passes its baseline when supplied.
The observation key contains issuer ID, basis, fiscal period and metric.
Monthly sales, cumulative income and balance sheet dates stay separate.

The coverage status and record count describe the current response.
The history and retained counts include earlier snapshots. A record marked
retained keeps its prior retrieval timestamp. An unchanged value can be
reported again without adding a revision. Corrections require a newer
source date and retain earlier amounts and dates. A conflicting or invalid
history aborts the refresh before replacing the active file. This protects
newly observed periods and cannot restore prior months missing from all
available snapshots.

### Financial interval checks

The encrypted weekly.json report includes company_coverage for configured
filing issuers. Annual, quarterly, cumulative, monthly and closing balance
observations stay separate. The six required manufacturers retain their
presence check. A combined Sandisk and Western Digital label cannot satisfy
either company. Other missing issuers remain visible without blocking trade
checks. A known issuer with monthly revenue alone has no quarterly coverage.

The gap count measures discontinuities between observed quarterly revenue
intervals within a source, scope and unit. It cannot detect missing years
before or after the observed range. Each annual or quarterly revenue interval
lists flow metrics without an unambiguous match on both dates. Balances need
the same end date. Noncurrent debt alone does not satisfy total debt.
Missing means unavailable for this comparison, even when the metric exists
in another source or is inapplicable to an issuer. Review unspecified scopes
before comparing firms. Counts are observations, never sums of issuer values.

SEC income statement quarters use an explicit three-month amount when
available, including a fiscal year-end period in a 10-K. Otherwise Q4 can
be calculated as fiscal-year flow less nine-month flow using the same
concept, fiscal year, start date, currency and compatible accession dates.
Conflicting comparative amounts block subtraction. The calculation preserves
both inputs. No quarter is calculated by subtracting balances or percentages.
A ratio combining two derived flows requires matching input filings and
intervals. The first SEC watch with concept version 4 refreshes older caches.

### Korean consolidated accounts

The opt-in context refresh requests Samsung Electronics and SK hynix from
the configured start year, subject to the 2015 floor in the
[OpenDART single-company statement guide](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020).
Each completed business year adds four requests per issuer. An authorization
or quota stop leaves the remaining DART jobs unrequested. Check the
unavailable list for those stops and report-specific gaps such as status 013.

Use the consolidated income statement or comprehensive income statement
concept `ifrs-full_ProfitLoss` for group net income. Keep profit attributable
to owners or minority interests separate. The Q4 calculation covers revenue,
gross profit, operating income and net income when the annual statement and
the nine-month cumulative field agree on the identifiers below. A negative
difference is a loss or decline in the cumulative amount and may include
year-end adjustments. The calculation does not establish a reported Q4 value.

For Q2 and Q3, the income statement's current amount is the three-month
figure. Store the explicit cumulative field separately under year to date.
For interim cash flows after Q1, require an explicit cumulative amount.
Never use the unqualified current amount as a standalone quarterly cash
flow. Compute a quarter only from adjacent cumulative periods with matching
issuer, year, consolidated scope, account, unit, source and vintage. Q4 uses
annual less nine months. Keep signed purchases for audit and subtract their
magnitude from operating cash flow for FCF. The source link targets the
current report. The calculation displays both filing numbers. The report
code and receipt number do not establish an original publication date.

The [SK hynix newsroom](https://news.skhynix.com/en/) releases for FY2024 and FY2025
each include an annual table and a separate fourth-quarter table. Read the
period from the first amount column in each KRW billion table. Keep the
reporting basis in the uniqueness key because both periods end in December.
Do not infer a period from the publication year or treat comparison columns
as new filings. A Q4 newsroom value and a calculated OpenDART Q4 value are
two sources for comparison and must never be added together.

### Kioxia annual history

With EDINET configured, context refresh uses [Kioxia IR announcements](https://www.kioxia-holdings.com/ja-jp/ir/news.html)
as search hints for the 2025 and 2026 annual submissions. It searches the
June filing window through July 5 for later years. The list response must
confirm issuer E35948, annual report type 120, submission day, March year
end and an available report. Setting JP_EDINET_DOCUMENT_ID explicitly
restricts the refresh to that document. Earlier annual filings and
amendments outside this window require separate verification.

Use only consolidated yen values. Previous fiscal year dates can anchor
Prior1YearDuration. The consolidated IFRS table on page 2 of
[report S100YJ18](https://disclosure2dl.edinet-fsa.go.jp/searchdocument/pdf/S100YJ18.pdf)
also identifies March 2022 through March 2026. The reviewed mapping applies
to that report alone. Preserve month precision unless a filing establishes
a day. Never invent an amount when the CSV lacks a comparative. Group
overlapping disclosures by metric, basis, scope, unit and fiscal month.
Retain the latest dated figure and link the earlier evidence. Reject
conflicting year ends and ambiguous filing order.

### Policy history during source outages

Local policy refreshes read the active timeline before fetching. Release
builds use the accepted policy file in the resumed ready artifact. When the
accepted policy timeline differs from the national checkpoint, supply
`-f policy_run=52886202677` alongside `-f resume=52911520211` for the first
follow-up to that deployment. Use a successful ready run containing the
approved timeline while those artifacts remain available. A checkpoint alone
does not supply an accepted timeline.

The source and document ID identify a document. Fresh documents replace
older versions, including date corrections. Documents absent from the latest
response retain their original vintage and retrieval time. Inspect
`retained.counts` and `unavailable` in the policy JSON before promotion.
A complete outage leaves the local pointer unchanged and fails the refresh.
Release packaging requires all four policy sources. An incomplete response
is evidence of a gap in retrieval, never proof that a rule was withdrawn.

### Different release months by reporter

For a release, `end` is the US endpoint and the default for Japan. Supply
`jp_end` to set a different Japan endpoint. The CLI equivalent is
`--end 2026-10 --jp-end 2026-11`. Each reporter has its own expected
month set. A checkpoint outside either window fails validation. The
Japan-only seven-product smoke probe uses the Japanese endpoint.

The December 25, 2026 e-Stat publication identifies November
[exports](https://www.e-stat.go.jp/en/stat-search/database?statdisp_id=0004049306)
as detailed and [imports](https://www.e-stat.go.jp/en/stat-search/database?statdisp_id=0004049326)
as provisional at nine digits. The monthly manifest preserves this reviewed
status. Update the reviewed status and rebuild the affected month when a
new edition supersedes it. An absent flag is not a finality guarantee.
A month reported by one economy cannot establish global completeness.

### Reviewing national aggregates and excluded partners

Run `gh workflow run world.yml --ref main -f month=2026-10` to investigate
one historical month. This diagnostic never changes an active vintage.
It sums bilateral declarations in native currency by flow and HS6. For
US Census it also requests the HS6 total without either country dimension,
following the [Census API guide](https://www.census.gov/foreign-trade/reference/guides/Guide_to_International_Trade_Datasets.pdf).
Japan uses explicit World rows when present in the e-Stat response.

Review the seven-day `national-review` artifact for signed differences
as a percentage of the World total and excluded native codes and labels.
The embedded status describes totals available in the original partner
query. The diagnostic fails on discrepancies over 1%, positive amounts
against zero totals, missing bilateral evidence with a known total, or
source errors. An unavailable total is reported separately and cannot prove
reconciliation. Excluded labels may be overlapping regions or confidential
buckets. Verify their definitions before adding country mappings.

The October 2026 review identified 18 US and 11 Japanese partner labels
missing from name-based matching. Aliases require a matching reporter,
source, native code and name. See [Census Schedule C](https://www.census.gov/foreign-trade/schedules/c/countrycodes.html)
and [Japan Customs country codes](https://www.customs.go.jp/toukei/sankou/code/country_e.htm).
Kosovo maps to the dashboard's XK. Japan code 523 remains separate from
Spain pending a territorial aggregation decision. Regional totals stay out
of bilateral sums.

Set `remap_partners=true` when rebuilding an earlier national checkpoint.
The release runner recollects months with an older or absent partner mapping
version. Months already rebuilt with the current version can resume after
an interruption. Use the accepted ready artifact as the comparison baseline.

### Independent Japan commodity comparison

For a complete national release run
`gh workflow run japan-totals.yml --ref main -f release=52924306112 -f year=all`.
Use a single year for diagnosis. This reads only the Japanese bilateral
panels from a successful encrypted release and checks them against the
[Japan Customs Values by Commodity series](https://www.customs.go.jp/toukei/info/tsdl_e.htm).
The source IDs in `jp_world.py` refer to fixed files for 2017–2025 and the
November 2026 [export](https://www.e-stat.go.jp/en/stat-search/files?stat_infid=000040552095)
and [import](https://www.e-stat.go.jp/en/stat-search/files?stat_infid=000040552096)
editions. November imports are provisional. Match source editions before
interpreting revisions.

The job checks cumulative values and direction before comparing HS6 sums
in yen. It publishes source digests, exact-match flags and signed percentage
differences only. A missing control or a difference exceeding 1% fails
the comparison. It cannot promote a vintage or deploy a service.
