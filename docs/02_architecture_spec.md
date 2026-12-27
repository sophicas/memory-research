# 02 — Architecture Specification

**Version:** `0.1.0`  
**Status:** Locked (Gate 0 baseline)  
**Target Runtime:** Windows 10/11 (`py -3.12`, Python-only runtime) & Linux development

---

## 1. Layered System Architecture

The system follows a strict **local-first, auditable, snapshot-immutable** layered architecture:

```mermaid
flowchart LR
    subgraph Sources["Permitted Sources (Post-Gate 1)"]
        T["Official Customs / Trade APIs & Downloads"]
        FX["ECB / BIS Period-Average FX"]
        Q["Qualitative Leads (RSS / Blocked X API v2)"]
        G["Natural Earth 1:50m GeoJSON (Local)"]
    end

    subgraph Pipeline["Python ETL & Governance (src/memory_intel)"]
        ING["ingestion/ (Rate-limited, Read-only Adapters)"]
        VAL["validation/ (21 Rules + Quarantine Queue)"]
        TRN["transforms/ (Taxonomy, Geo, FX, Unit Value, HHI, YoY/MoM)"]
        MIR["mirror/ (Strict 8-Key Match)"]
        SNAP["snapshots/ (Build, Hash, Backup, Atomic Swap)"]
        REF["refresh/ (Async Per-Source Orchestrator)"]
    end

    subgraph Store["Local Storage (Gitignored — DuckDB + Parquet)"]
        RAW["data/raw/ (Immutable permitted artifacts)"]
        CLN["data/cleaned/ (Native observations)"]
        DRV["data/derived/ (Derived indicators & mirror pairs)"]
        SNP["data/snapshots/ (current / last_good / last 12)"]
        AUD["data/audit/ (Append-only JSONL + DuckDB view)"]
        BKP["backups/ (Last 5 zip archives, outside data/)"]
    end

    subgraph App["Localhost Web App (127.0.0.1:8000)"]
        API["web/ (FastAPI Read-Only Snapshot API)"]
        UI["frontend/dist/ (Committed React/Vite/ECharts Bundle)"]
        EXP["reporting/ (Jinja2 Offline HTML + CSV/JSON Exports)"]
    end

    T --> ING
    FX --> ING
    Q -.->|Isolated qualitative_lead tier| ING
    ING --> RAW
    RAW --> VAL
    VAL -->|Pass / Warning| CLN
    VAL -->|Quarantine| AUD
    CLN --> TRN
    TRN --> DRV
    CLN --> MIR
    MIR --> DRV
    CLN --> SNP
    DRV --> SNP
    AUD --> SNP
    REF --> ING
    REF --> VAL
    REF --> SNAP
    SNP --> BKP
    SNP --> API
    G --> UI
    API --> UI
    API --> EXP
```

### Package Boundaries (`src/memory_intel/`)
| Subpackage | Responsibility |
|---|---|
| `core` | Config loader, `observation_status` enum (17 states), structured logging, secret-safety utilities, path management, append-only audit helpers. |
| `storage` | Abstract `StorageBackend` interface contract plus local DuckDB/Parquet implementation. |
| `ingestion` | `BaseAdapter`, token-bucket rate limiter, raw artifact writer, source-specific adapters (trade, FX, RSS, X). |
| `validation` | All 21 validation rules, anomaly checks, revision comparisons, quarantine queue writer. |
| `transforms` | Taxonomy/concordance mapping, geography/group mapping, ECB/BIS FX conversion, implied unit-value guards, YoY/MoM/share/HHI/ranking calculations. |
| `mirror` | Strict 8-key mirror-trade compatibility matcher and unadjusted FOB-vs-CIF gap calculation. |
| `snapshots` | Snapshot staging, SHA-256 manifest sealing, pre-promotion zip backup trigger, atomic pointer swap, rollback, retention pruning. |
| `refresh` | Async per-source refresh orchestrator, incremental state tracking, failure task generation, progress state for `/operator`. |
| `reporting` | Jinja2 self-contained static HTML briefing renderer (locally bundled Apache ECharts + `@media print`), CSV (UTF-8-BOM option), and JSON envelope exporters. |
| `i18n` | EN / ZH-CN string bundle loaders gated by glossary approval status. |
| `web` | FastAPI server bound strictly to `127.0.0.1:8000`, read-only snapshot APIs, refresh status endpoints, static serving of committed `frontend/dist/`. |

---

## 2. Replaceable `StorageBackend` Interface Contract

To ensure the analytical store can be migrated later (e.g., to a shared SQL database) without rewriting domain logic, all reads and writes pass through an abstract `StorageBackend` protocol/ABC in `src/memory_intel/storage/`:

| Method | Contract |
|---|---|
| `write_raw_artifact(source_id, vintage_id, payload, metadata) -> RawArtifactRef` | Persists immutable raw payload + SHA-256 hash in `data/raw/<source_id>/<vintage_id>/`. Never overwrites an existing vintage. |
| `append_native_observations(rows, batch_meta) -> int` | Writes validated source-native rows to `trade_observations_native` (idempotent on `(source_id, vintage_id, record_hash)`). |
| `write_derived_observations(rows, snapshot_id) -> int` | Writes derived metrics to `trade_observations_derived` (separate table; never mutates native). |
| `write_mirror_comparisons(rows, snapshot_id) -> int` | Writes strict 8-key mirror pairs to `mirror_comparisons`. |
| `write_validation_issues(issues) -> int` | Records validation findings and updates `quarantine_queue`. |
| `append_audit_event(event) -> None` | Appends a structured event (who, what, when, why, evidence, before/after hash) to the append-only JSONL audit log and exposes it via a DuckDB view. |
| `build_snapshot(snapshot_id, metadata) -> SnapshotManifest` | Materializes `analytics.duckdb` + `manifest.json` (with `file_sha256s`) inside `data/snapshots/<snapshot_id>/`. |
| `query(sql_or_spec, params, snapshot_id="current") -> ResultSet` | Executes read-only analytical queries against a pinned snapshot (`current`, `last_good`, or explicit `snapshot_id`). |
| `list_snapshots() -> list[SnapshotManifest]` | Returns retained snapshots sorted newest-first. |
| `promote_snapshot(snapshot_id) -> None` | Atomically updates `current` pointer after pre-promotion backup succeeds, moving prior `current` to `last_good`. |
| `rollback_to_last_good() -> SnapshotManifest` | Atomically restores `current` pointer to `last_good` and appends an audit event. |

**Default Local Implementation:** DuckDB (`analytics.duckdb`) querying columnar Parquet files (`pyarrow`). All runtime data lives inside gitignored `data/`.

---

## 3. Web Frontend & Offline Briefing Boundary

### Interactive Browser Application (`frontend/` + `web/`)
- **Frontend Stack:** React + Vite + TypeScript + Tailwind CSS v4 + custom semantic CSS tokens + Radix UI/shadcn-style accessible primitives + Lucide icons + TanStack Table (frozen-header dense grids) + Apache ECharts.
- **Committed Bundle:** Compiled `frontend/dist/` is **committed to Git** (explicitly un-ignored in `.gitignore`). Windows end-users run **Python only** with zero Node.js requirement. Node.js/npm/pnpm are used only when rebuilding the UI.
- **Backend Server:** FastAPI + Uvicorn bound strictly to **`127.0.0.1:8000`** (configurable via `APP_HOST` / `APP_PORT` in `.env`, defaulting to localhost only). No external network exposure.
- **Responsive Design:** Desktop-first polished at `1440px` and `1024px`; clean readable fallback at `768px` and `390px`.
- **Map Asset:** Local public-domain Natural Earth `1:50m` GeoJSON in `assets/geo/`, keeping HK/MO/TW/SG/EU distinct. Non-mappable codes (`World`, `Areas, nes`, `Confidential`) display in a dedicated side rail below the map.

### Static Offline HTML Briefings (`reporting/`)
- **Role of Jinja2:** Jinja2 is used **solely** for generating self-contained offline HTML briefings (not for the interactive web app UI).
- **Offline Interactive Charts:** Exported HTML briefings bundle Apache ECharts locally inline (**zero CDN calls**).
- **Print / PDF:** Briefings include `@media print` CSS rules for clean pagination, warm-paper institutional styling, and readable black-and-white/color print output.
- **Other Exports:** CSV (with optional UTF-8-BOM for Microsoft Excel on Windows) and JSON (wrapped in a reproducibility metadata envelope pinned to `snapshot_id`).

---

## 4. Async Refresh, Atomic Snapshot Swap & Stale Fallback

1. **Per-Source Async Refresh (`/operator` & CLI):**
   - Independent sources refresh asynchronously in the background within their configured rate limits.
   - The UI polls live per-source progress (`queued`, `running`, `succeeded`, `failed`, `stale`, `blocked`).
   - A failed source generates a structured failure task containing: `source`, `failure`, `impact`, `last_successful_update`, `suggested_action`, `priority`, and `owner`.
2. **Continuous Availability (`last_good`):**
   - The application **always** serves the `last_good` / `current` validated snapshot during a refresh or after a refresh failure.
   - If a source fails to refresh or passes `> 15 days` beyond its expected release lag, its series remains visible from `last_good` with a prominent `stale` warning badge.
3. **Atomic Snapshot Promotion:**
   - Stage new `analytics.duckdb` + Parquet references + `manifest.json` (with SHA-256 checksums for every file) under `data/snapshots/<new_snapshot_id>/`.
   - Verify integrity, schema version, and manifest checksums.
   - **Trigger automatic local zip backup** of the outgoing state into `backups/` (outside `data/`).
   - Atomically swap the `current` pointer to `<new_snapshot_id>` and mark the previous `current` as `last_good`.
   - If any step fails, abort promotion, keep `last_good` active, and log the failure in `audit_log`.
4. **Retention Policy:**
   - **Snapshots:** Retain `current`, `last_good`, and prior snapshots up to **last 12 snapshots** (configurable).
   - **Raw Files:** Retain up to **24 months** (subject to the strictest source-specific licence rule).
   - **Disk Warning Cap:** Surface an operator warning when `data/` approaches/exceeds **10 GB**.

---

## 5. Local Backup & Restore Policy

- **Location:** `backups/` directory at the repository root — **outside `data/`** and strictly gitignored.
- **Triggers:**
  1. **Automatic:** Zip archive created immediately before every snapshot promotion.
  2. **Manual:** CLI command (`python scripts/cli.py backup`) for ad-hoc backups.
- **Scope:** Archives `data/` snapshots/metadata and `data/audit/` append-only logs (excluding regenerable temp caches and secrets like `.env`).
- **Retention:** Automatically prune oldest archives to keep the **last 5 zip backups**.
- **Validity Requirement:** A backup is not considered valid until an automated or manual restore test succeeds into a clean temporary directory and verifies manifest SHA-256 checksums.

---

## 6. Strict Isolation of Qualitative Tier (`qualitative_lead`)

Qualitative and expert commentary sources (institutional newsletters, RSS feeds, and gated X API v2) are isolated both structurally and visually from quantitative trade observations:

- **Separate Configuration:** Stored exclusively in `config/sources/qualitative/` and validated against `schemas/qualitative_source.schema.json` (Phase 1).
- **Mandatory Tier Tag:** `source_tier: qualitative_lead`. Every item carries an explicit label (`INTERPRETATION` or `UNVERIFIED_LEAD`).
- **Zero Numeric Contamination:** Qualitative records **never** enter `trade_observations_native`, `trade_observations_derived`, rankings, HHI, mirror comparisons, or headline totals.
- **Gating:** X API v2 remains marked **`blocked`** until the maintainer approves a paid tier and provides `X_BEARER_TOKEN` in `.env`. Named X expert handles remain blank until maintainer approval.
- **Unverified Leads:** Unverified discovery leads (e.g., Moneyrecipe) are documented strictly in `docs/07_rejected_sources_log.md` and excluded from production trade pipelines.

---

## 7. Security, Secrets & Windows 10/11 Runtime

- **Secrets:** Plain gitignored `.env` file locally + `.env.example` template with empty placeholder names. Zero OS Credential Manager popups. Zero secrets in Git, logs, exports, or API responses.
- **Network Binding:** Localhost only (`127.0.0.1:8000`). No external telemetry or third-party AI calls without explicit approval.
- **Auditability:** Append-only JSONL audit log (`data/audit/`) recording who, what, when, why, evidence, and before/after hashes for source changes, mappings, manual overrides, approvals, rejections, deletions, and report publications. Manual overrides must be reversible.
- **Windows 10/11 Target:** Virtualenv created with `py -3.12 -m venv .venv`; launched via `scripts/windows/run.bat` wrapping `scripts/windows/start.ps1` (auto-opens `http://127.0.0.1:8000`). No admin rights required.
