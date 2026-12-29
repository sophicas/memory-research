# Global Memory Industry Intelligence System (`memory-research`)

A local-first, auditable trade-intelligence platform focused on global memory semiconductors (`HS 854232` baseline, separate SSD `HS 852351`, and national 8/10-digit extensions where defensible).

> **Status: `REAL_PARTIAL` Wave 1 Snapshot Promoted — Gate 1 Closed for Automated Ingestion**
> The active promoted snapshot (`snap_20261228_214526_804193`, `REAL_PARTIAL`, `is_synthetic: false`) contains 9,933 real rows across 6 EU bilateral reporters (`DE`, `NL`, `IE`, `FR`, `IT`, `AT`) plus Singapore (`SGP`, `WORLD`-only), 260 valid intra-EU mirror pairs, and 64 quarantined Singapore 8-digit national codes pending concordance review. Automated live ingestion remains closed in `config/app.yaml` (`live_ingestion_enabled: false`, `gate_1_approved: false`) pending maintainer **Gate 1** sign-off in `docs/06_rights_decision_log.md`.
>
> **Coverage & Source Restrictions:** US Census (`US_CENSUS_API_KEY`), Korea Customs (`DATA_GO_KR_SERVICE_KEY`), and Japan e-Stat (`JAPAN_ESTAT_APP_ID`) remain key-required; `trade_cn_gacc`, `qual_x_api_v2` (`handles: []`), and `DRAMeXchange` remain `blocked`; `UN Comtrade` preview data is excluded pending written UNSD redistribution permission; and `Moneyrecipe` remains logged strictly as `UNVERIFIED_LEAD`. Absent direct US↔CN/KR↔CN/JP↔TW arcs reflect unconnected reporter APIs/keys, not zero trade.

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

### Windows 10/11 (Target Runtime — Zero Admin, Zero Node.js)

```powershell
# One-time setup (creates .venv, installs pinned requirements, copies .env, builds demo snapshot)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows\setup.ps1

# Launch server strictly on http://127.0.0.1:8000 and open default browser
scripts\windows\run.bat
```

*(Node.js is only required when rebuilding `frontend/`. The pre-compiled `frontend/dist/` bundle is committed in Git.)*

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
- [`docs/06_rights_decision_log.md`](docs/06_rights_decision_log.md) — Source rights review & Gate 1 approval log
- [`docs/07_rejected_sources_log.md`](docs/07_rejected_sources_log.md) — Rejected/deferred sources & unverified leads
- [`docs/08_research_methodology.md`](docs/08_research_methodology.md) — Research methodology & evidence labelling
- [`docs/09_refresh_runbook.md`](docs/09_refresh_runbook.md) — 13-step refresh orchestrator, stale fallback & recovery runbook
- [`docs/10_acceptance_checklist.md`](docs/10_acceptance_checklist.md) — 18-point Section 23 Acceptance Checklist & 11-point Definition of Done
- [`docs/11_monthly_briefing_process.md`](docs/11_monthly_briefing_process.md) — Monthly executive briefing workflow
- [`docs/12_maintenance_handover.md`](docs/12_maintenance_handover.md) — Windows/Linux operations, backups, Gate 1 procedure & Phase 8 roadmap
- [`docs/glossary_en_zh.yaml`](docs/glossary_en_zh.yaml) — Draft EN ↔ ZH-CN industry glossary (pending maintainer approval)

---

## Security & Source Rights Notice

- **Scope**: This repository supports **personal, non-commercial research only**. However, **each data source's own terms and licence independently remain controlling** (including clauses defining internal-business or trading use) and are logged per source prior to Gate 1.
- **Secrets**: Never commit `.env`, API keys, bearer tokens, or credentials. Keep the local web application bound strictly to `127.0.0.1`.
- **External publication**: Outputs are for local/internal review only; external publication is not permitted without explicit source-rights clearance and maintainer approval.
