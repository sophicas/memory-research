# Global Memory Industry Intelligence System (`memory-research`)

A local-first, auditable trade-intelligence platform focused on global memory semiconductors (`HS 854232` baseline, separate SSD `HS 852351`, and national 8/10-digit extensions where defensible).

> **Status: Phase 1 — Schemas, Source Catalogue, Rights Logs & Reference Taxonomies (STOPPED at Gate 1)**
> No live trade, X, or RSS API calls or real-data ingestion have been executed. Live ingestion begins only after explicit maintainer **Gate 1** sign-off in `docs/06_rights_decision_log.md` (`config/app.yaml`: `live_ingestion_enabled: false`, `gate_1_approved: false`).

---

## Architecture Summary

| Layer | Technology | Role |
|---|---|---|
| **Runtime** | Python 3.12+ (`src/` layout) | Pipeline, validation, transforms, mirror matching, CLI, local web server |
| **Analytical Store** | DuckDB + Parquet (behind replaceable `StorageBackend` interface) | Local-only `raw/`, `cleaned/`, `derived/`, `snapshots/`, and `audit/` layers |
| **Backend API** | FastAPI + Uvicorn + Pydantic v2 | Binds strictly to `127.0.0.1:8000`; serves read-only snapshot API + compiled UI |
| **Browser UI** | React + Vite + TypeScript + Tailwind CSS v4 + Radix UI/shadcn-style + Lucide + TanStack Table + Apache ECharts | Compiled `frontend/dist/` committed to Git so Windows runtime requires Python only |
| **Offline Briefings** | Jinja2 static HTML (`@media print` + locally bundled ECharts) + CSV (UTF-8-BOM option) + JSON | Self-contained, reproducible exports from frozen snapshots (zero CDN calls) |
| **Config & Catalogues** | YAML validated by JSON Schema (Draft 2020-12) | Source catalogues, rights checklists, taxonomies, geography, EN/ZH-CN glossary |
| **Backups** | Automatic zip archive before snapshot promotion + manual CLI | Keeps last 5 archives in `backups/` (outside `data/`) |

Qualitative/expert commentary (`config/sources/qualitative/`) is strictly isolated in the `qualitative_lead` tier and never mixed into numeric trade observations.

---

## Quickstart

### Windows 10/11 (Target Runtime)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
pytest -v
```

*(Automated launchers `scripts/windows/setup.ps1`, `scripts/windows/start.ps1`, and `scripts/windows/run.bat` will be added in the application phase. Node.js is only required when rebuilding `frontend/`.)*

### Linux / Development

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
pytest -v
```

---

## Repository Layout

```text
memory-research/
├── .github/workflows/ci.yml   # Lightweight pytest CI on push/PR
├── .env.example               # Placeholder variable names only (never secrets)
├── pyproject.toml             # Python 3.12 package, pytest, and ruff config
├── requirements.in            # Top-level dependency ranges
├── requirements.txt           # Exact pinned lockfile
├── docs/                      # Engineering specs (01–05+) and draft EN/ZH-CN glossary
├── config/                    # Sources, qualitative leads, taxonomy, geography, FX, modules
├── schemas/                   # JSON Schemas (Draft 2020-12)
├── assets/geo/                # Public-domain Natural Earth 1:50m GeoJSON + provenance
├── frontend/                  # React/Vite/TS/Tailwind v4/ECharts UI (dist/ committed)
├── src/memory_intel/          # Python package (core, storage, ingestion, validation, ...)
├── scripts/windows/           # Windows launch scripts
└── tests/                     # Synthetic-only tests + security/secret scanner
```

`data/` and `backups/` are strictly gitignored local runtime directories.

---

## Development Workflow

- **PR per phase**: Create a feature branch off `main`; never push directly to `main`.
- **CI**: GitHub Actions runs `pytest -v` on every push and pull request using Python 3.12.
- **Maintainer approval**: The maintainer is the sole approver for all gates (Gate 0, Gate 1, Gate 2, and V1 acceptance), glossary sign-off, X expert handles, and any paid data tiers.
- **Tests**: Synthetic fixtures only — never depend on live external APIs.

---

## Key Specifications

- [`docs/01_requirements_decisions.md`](docs/01_requirements_decisions.md) — Resolved contradictions C1–C11, locked Q1–Q27, `/grill-me` Rounds 1–3
- [`docs/02_architecture_spec.md`](docs/02_architecture_spec.md) — Layered architecture, `StorageBackend` contract, snapshot swap, backup policy
- [`docs/03_data_dictionary.md`](docs/03_data_dictionary.md) — 36 observation fields, 17 `observation_status` enums, core tables (13 attributes/field)
- [`docs/04_formula_catalog.md`](docs/04_formula_catalog.md) — Financial conventions, USD/FX rules, rounding, unit-value guards, formulas
- [`docs/05_validation_spec.md`](docs/05_validation_spec.md) — 21 validation rules, quarantine workflow, calibrated review triggers
- [`docs/glossary_en_zh.yaml`](docs/glossary_en_zh.yaml) — Draft EN ↔ ZH-CN industry glossary (pending maintainer approval)

---

## Security & Source Rights Notice

- **Scope**: This repository supports **personal, non-commercial research only**. However, **each data source's own terms and licence independently remain controlling** (including clauses defining internal-business or trading use) and are logged per source prior to Gate 1.
- **Secrets**: Never commit `.env`, API keys, bearer tokens, or credentials. Keep the local web application bound strictly to `127.0.0.1`.
- **External publication**: Outputs are for local/internal review only; external publication is not permitted without explicit source-rights clearance and maintainer approval.
