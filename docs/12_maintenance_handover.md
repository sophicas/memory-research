# 12 — Maintenance Handover & Operations Guide

**System:** Global Memory Industry Intelligence System (`sophicas/memory-research`)  
**Audience:** Maintainer (sole approver for gates, mappings, releases, and source rights)  
**Target Runtime:** Windows 10/11 (zero-admin, Python 3.12 only; zero Node.js required at runtime)  
**Dev / CI Environment:** Linux / GitHub Actions (Python 3.12)

---

## 1. Quick Operations Reference

### 1.1 Windows 10/11 (Target Runtime)

All scripts in `scripts/windows/` are user-scoped, require **no administrator privileges**, preserve any existing `.env`, never invoke Node.js/npm at runtime, and bind strictly to `127.0.0.1:8000`.

```powershell
# One-time setup (creates .venv with py -3.12, installs pinned requirements.txt,
# copies .env.example -> .env ONLY if missing, verifies frontend/dist/index.html,
# and builds a SYNTHETIC demo snapshot if no active snapshot exists yet)
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows\setup.ps1

# Daily launch (activates .venv, opens http://127.0.0.1:8000, starts Uvicorn)
scripts\windows\run.bat

# Optional: start without opening a browser tab
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\windows\start.ps1 -NoBrowser
```

### 1.2 Linux / Development

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
[ -f .env ] || cp .env.example .env

# Build offline synthetic demo snapshot (if data/snapshots/current.pointer missing)
python scripts/cli.py build-demo-snapshot

# Run localhost server (strictly 127.0.0.1:8000)
uvicorn memory_intel.api.app:app --app-dir src --host 127.0.0.1 --port 8000

# Run full test suite
pytest -v
```

### 1.3 Rebuilding the Frontend (Optional — Node.js Only Needed When Editing UI)

The compiled `frontend/dist/` bundle is **committed to Git** so Windows runtime requires Python only. After modifying files in `frontend/src/` or `frontend/index.html`:

```bash
cd frontend
npx tsc --noEmit && npm run build
```

Commit the updated `frontend/dist/` alongside the source changes.

---

## 2. Backup, Restore & Snapshot Retention CLI

Automatic local zip backups run before each snapshot promotion and retain the **last 5 archives** in `backups/` (outside `data/`). Retention defaults in `config/app.yaml`: 24 months raw (per strictest licence), last 12 snapshots, 10 GB disk warning cap.

```bash
# List retained snapshots and last_good pointer
python scripts/cli.py snapshots

# Create a manual local zip backup in backups/
python scripts/cli.py backup

# Restore from a zip archive safely (verifies SHA-256 hashes & blocks zip-slip paths)
python scripts/cli.py restore --archive backups/<backup_file>.zip --target-dir <restore_dir>
```

---

## 3. Refresh Orchestration & Stale Fallback

See [`docs/09_refresh_runbook.md`](09_refresh_runbook.md) for the complete 13-step refresh orchestrator, incremental update semantics, revision alerts, failure task queue, and stale fallback (`last_good` snapshot retained when a source fails or lags `> 15 days`).

```bash
# Run CLI refresh (synthetic mode allowed pre-Gate 1; live mode returns blocked/403)
python scripts/cli.py refresh --synthetic-fixtures

# Export reproducible artifacts from active snapshot
python scripts/cli.py export-briefing --output data/exports/briefing.html
python scripts/cli.py export-csv --bom --include-caveats-header --output data/exports/trade.csv
python scripts/cli.py export-json --output data/exports/trade.json
```

---

## 4. Maintenance Tasks

### 4.1 Adding or Updating a Source

1. Create or edit a YAML file under `config/sources/` (or `config/sources/qualitative/` for non-numeric commentary).
2. Populate all **27 catalogue fields** and **16 rights checklist items** (leave unresolved items explicitly marked `UNRESOLVED` or `blocked`).
3. Never commit API keys or tokens; add only empty placeholder variable names to `.env.example`.
4. Run `pytest tests/test_schemas.py tests/test_configs.py tests/test_security_secrets.py`.
5. Record the licensing decision in `docs/06_rights_decision_log.md` (or rejection rationale in `docs/07_rejected_sources_log.md`).

### 4.2 Updating Product Taxonomy or Geography Mappings

1. Edit `config/taxonomy/product_taxonomy_v1.yaml` and `config/taxonomy/concordance_hs2022_national.csv` (keep SSD `HS 852351` strictly separate from Memory IC `HS 854232`).
2. Bump the taxonomy/mapping version so snapshot manifests stay reproducible.
3. For geography updates, edit `config/geography/entities.yaml`, `groups.yaml`, or `boundary_map.yaml` (preserving `ADM0_A3`/`ISO_A3_EH` keys so Taiwan, HK, Macau, Singapore, and EU aggregates remain distinct).
4. Re-run `pytest tests/test_configs.py tests/test_mappings.py tests/test_validation.py`.

### 4.3 Approving the ZH-CN Glossary (Enabling Language Toggle)

1. Review all draft entries in `docs/glossary_en_zh.yaml`.
2. Update `status: draft` → `status: approved` only after maintainer sign-off.
3. Enable the `EN / 中文` toggle in `frontend/src/components/Layout.tsx` and `frontend/src/i18n/` and rebuild `frontend/dist/`.

---

## 5. Gate 1 Sign-Off Procedure (Unlocking Live Ingestion)

Live trade/FX/RSS API ingestion is **strictly closed** by default (`POST /api/operator/refresh {"synthetic_fixtures": false}` returns HTTP `403`). To open Gate 1 for approved sources only:

1. Review each target source's official terms of service (including internal-business/trading clauses independently of personal research classification) and complete all 16 items in its rights checklist.
2. Record explicit maintainer approval date, scope, and rate-limit caps in `docs/06_rights_decision_log.md`.
3. Add required free registered API keys **locally only** in your gitignored `.env` file (never commit `.env`).
4. Set `gate_1_approved: true` and `live_ingestion_enabled: true` in `config/app.yaml` only for approved sources.
5. Keep **`qual_x_api_v2` strictly `blocked`** unless a paid X API v2 tier is explicitly approved and `X_BEARER_TOKEN` is provisioned in `.env`.
6. Execute bounded smoke verification (1 small request per adapter) before any historical backfill.

---

## 6. Post-V1 Deferred Roadmap (Phase 8 — Entry Gates Required)

All Phase 8 items remain explicitly **out of scope** until V1 Gate 3 human acceptance is signed off:

| Track | Scope | Explicit Entry Gate |
|---|---|---|
| **8.1 Full Coverage Expansion** | Expand reporters, national 8/10-digit DRAM/NAND/HBM codes, and 2017+ historical depth | Gate 1 rights sign-off + bounded smoke audit per source |
| **8.2 Non-Trade Modules** | Company Master & Financials → Supply Chain & Capacity → Demand Context → Prices & Cycle Indicators → Macro / Policy / Geopolitics | Individual source-rights clearance & schema approval (`config/modules/deferred_modules.yaml`) |
| **8.3 Hosted / Shared Access** | External or boss-facing hosted web app link | Separate security, authentication, and redistribution-licensing review |
| **8.4 Forecasting & Opinions** | Quantitative forecasting or human-reviewed investment rating layer | Separate methodology specification & maintainer sign-off |
| **V1.1 Convenience Items** | Local bookmarks & observation-linked notes (`data/notes/`), live ZH-CN UI toggle, optional Windows Task Scheduler automation | Maintainer glossary approval / V1.1 backlog prioritization |

## Local candidate verification

Run `python scripts/cli.py check-candidates --month 2025-11 --hs6 854232` before considering new sources. This checks adapter request construction with inert credentials, reads key presence from the process environment and evaluates the configured access guards without making HTTP calls. It neither loads a .env file nor prints credentials. Supply an approved e-Stat table ID with `--japan-table` to exercise the table request. It does not verify that the table contains the requested month or product. A successful command is not a source approval.

For approved non-synthetic refreshes, supply the upstream release identifier using `--vintage-id`. The identifier alone does not supply source-specific filters, grant rights or validate a mapping. US Census, Japan and UN Comtrade still need reviewed canonical mappings before live use. Hong Kong remains outside the Wave 1 override.

For authorized Wave 1 trials use separate data directories for `--eurostat-reporters EU27_2020` and `--eurostat-reporters DE,NL,IE,FR,IT,AT`. The range `--periods 2024-01:2025-12` is inclusive. Leave promotion off during review. Compare requested periods with recorded periods and inspect missing Eurostat slices, missing SingStat filters, valuation coverage and validation warnings before a release decision. Never combine EU aggregate totals with member totals.
