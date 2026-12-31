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
- **Frontend:** React 18, TypeScript, Tailwind CSS, Vite, `echarts/core` (tree-shaken), Canvas2D orthographic `Globe3D`, Natural Earth 1:50m GeoJSON maps, and `flag-icons` SVGs.
- **Data Isolation:** Runtime datasets (`data/`, `backups/`), credentials (`.env`), and restricted UN Comtrade preview files (`data/asia/`) are **gitignored** and never committed to GitHub.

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
| `config/app.yaml` | App & governance flags (**Gate 1 remains closed**) |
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
| `/` | `OverviewPage.tsx` | Executive overview, 3D Globe / 2D Map, monthly trend, HS6 unit values (`USD/kg`), product breakdown, reporter rankings, and **`CountryPairExplorer`** |
| `/trade` | `TradePage.tsx` | Filterable trade table (configurable rows per page `25–500`), **Comparison** overlay (`Line`/`Area`/`Stacked Bar`/`Index=100`), **Corridor Matrix Heatmap** with searchable country dropdowns, Composition & HHI |
| `/industry` | `IndustryPage.tsx` | Currently cleared to an empty placeholder awaiting redesign |
| `/mirror` | `MirrorPage.tsx` | **`Trade Data Verification`** — clickable discrepancy cards (`Large Gap ≥10%`, `FOB/CIF Band 2–10%`, `Close Match <2%`, `Missing Counterpart`), rows-per-page selector, CSV/JSON download |
| `/evidence` | `EvidencePage.tsx` | **`Data Sources & Downloads`** — dataset processing summary, permissible CSV/JSON export links, source catalogue & rights inspection |
| `/methodology` | `MethodologyPage.tsx` | Formulas, integrity guards, validation rules, and searchable EN ↔ ZH-CN glossary |
| `/operator` | `OperatorPage.tsx` | Pipeline status, snapshots & quarantine admin (accessed via subtle header gear icon) |
| `/history`, `/briefing` | Redirect → `/` | Consolidated into Overview / removed from primary nav |

### Key Shared Components (`frontend/src/components/`)
- **`Globe3D.tsx`** — Dark-navy Canvas2D orthographic globe with smooth zoom/focus and flat continuous directional arrows.
- **`WorldMap.tsx`** — ECharts 2D world map pinned top/bottom at `1x` minimum zoom with 6-tier stepped USD legend.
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

### Cloud Run Bundle & Deploy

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

`prepare_cloud_run_bundle.py` writes a root-anchored `.gcloudignore` excluding `.git/`, `.env*`, `node_modules/`, `/data/raw/`, `/data/backups/`, and `/data/asia/` (restricted UN Comtrade preview).

---

## 6. Configured Credentials (Names Only — Zero Secret Values)

Stored only in gitignored `.env` (`chmod 600`) and encrypted **GitHub Actions Repository Secrets** (`sophicas/memory-research`):

`BEA_API_KEY`, `BLS_API_KEY`, `BOT_EXCHANGE_RATE_API_TOKEN`, `BOT_STATISTICS_API_TOKEN`, `DE_GENESIS_API_TOKEN`, `EIA_API_KEY`, `FINNHUB_API_KEY`, `FRED_API_KEY`, `GNEWS_API_KEY`, `JAPAN_ESTAT_APP_ID`, `JP_EDINET_API_KEY`, `KR_DART_API_KEY`, `MARKETAUX_API_KEY`, `MX_INEGI_API_TOKEN`, `SEC_USER_AGENT`, `UN_COMTRADE_API_KEY`, `USITC_DATAWEB_API_KEY` *(expires 2027-01-12)*, `US_CENSUS_API_KEY`, `WTO_API_KEY`.

---

## 7. Project Guardrails

- Keep `config/app.yaml` Gate 1 closed (`gate_1_approved: false`, `live_ingestion_enabled: false`) until explicit maintainer sign-off.
- Keep `trade_cn_gacc`, `qual_x_api_v2`, and `prices_public_references` blocked.
- Never commit `.env`, API keys, `data/`, `backups/`, or raw UN Comtrade preview artifacts.
- Never redistribute restricted UN Comtrade data (`data/asia/`) on public GitHub or Cloud Run.
- Work directly on the single canonical **`main`** branch (`git pull --ff-only origin main` before pushing).
