# Global Memory Industry Intelligence System

An interactive dashboard for tracking global memory semiconductor trade (`HS 854232` — DRAM, NAND/NOR Flash, SRAM, HBM), bilateral corridors, product unit values, and cross-source data quality.

Use [local development on 8081](http://127.0.0.1:8081/) for daily work. [Private Cloud Run on 8082](http://127.0.0.1:8082/) requires the [authenticated proxy](docs/guides/deployment.md#private-dashboard). Reserve it for checking deployed releases.

---

[Documentation index](docs/README.md) · [Local setup](docs/guides/codebase.md) · [Deployment](docs/guides/deployment.md) · [Data sources](docs/sources/api-directory.md)

## Features

- **Overview (`/`)** — Interactive 3D globe (with table view) of bilateral flows, monthly trends (`1M`–`All`), HS6 unit values (`USD/kg`), product breakdowns, reporter rankings, and a **Country Pair Explorer** (`In / Out / Both`, trade gap, `Line / Area / Bar`, and top partner `%` share).
- **Trade Explorer (`/trade`)** — Filterable trade table (`25–500` rows/page), overlaid **Comparison** chart (`Line / Area / Stacked Bar / Index = 100`), **Corridor Matrix Heatmap** with searchable country dropdowns, and HHI concentration.
- **Trade Data Verification (`/mirror`)** — Cross-checks exporter (FOB) vs importer (CIF) reports with discrepancy cards (`≥10%`, `2–10%`, `<2%`, missing counterpart) and CSV/JSON export.
- **Data Sources & Downloads (`/evidence`)** — Active dataset summary, processing steps, and CSV/JSON downloads.
- **Methodology (`/methodology`)** — Formulas, validation rules, and searchable EN ↔ ZH-CN glossary.
- **Operator (`/operator`)** — Pipeline status, snapshot versions, and validation queue (header gear icon).
- **Bilingual UI** — Full English / 中文 toggle.

---

## Tech Stack

- **Backend:** Python 3.12+, FastAPI, DuckDB, Parquet
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, ECharts, Canvas2D orthographic globe
- **Hosting:** Google Cloud Run (`asia-southeast1`, `2Gi` RAM)

---

## Quick Start

```bash
# Install Python dependencies
pip install -r requirements.txt

# Run tests
pytest -q

# Build frontend
cd frontend
npm ci
npx tsc --noEmit && npm run build
cd ..

# Start server (serves API + built frontend)
python3 -m uvicorn memory_intel.api.app:app --app-dir src --host 127.0.0.1 --port 8081
```

Then open http://127.0.0.1:8081/. This standalone command uses the checkout's configured data. For the recovered dataset, use the workspace launcher instead.

---

## Project Layout

```
├── src/memory_intel/   # FastAPI backend, DuckDB queries, ingestion, normalization, mirror checks
├── frontend/           # React + TypeScript + Vite dashboard (built to frontend/dist/)
├── config/             # Source catalogue YAMLs, supply-chain metadata, app config
├── schemas/            # JSON schemas for observations, manifests, and catalogues
├── scripts/            # CLI tools, refresh scripts, Cloud Run bundle builder
├── tests/              # pytest suite
└── docs/               # Codebase guide, API list, formulas, validation rules, EN/ZH glossary
```

---

## Configuration

Copy `.env.example` to `.env` for local credentials. See the [deployment guide](docs/guides/deployment.md) for credential names and the [API directory](docs/sources/api-directory.md) for source details.
