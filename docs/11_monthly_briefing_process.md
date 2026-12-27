# 11 — Monthly Briefing Process & Reproducibility Workflow

> **Status:** V1 Standard Operating Procedure  
> **Related Docs:** `docs/08_research_methodology.md`, `docs/09_refresh_runbook.md`  
> **Deliverable Format:** Self-contained 14-section Executive HTML Briefing (inline Apache ECharts 5.6.0, zero CDN) + filtered CSV & JSON bundles

---

## 1. End-to-End Monthly Workflow

1. **Confirm Gate & Source Readiness**
   - Review `/operator` (or `python scripts/cli.py snapshots`) for stale sources, licence review dates, and blocked status (`qual_x_api_v2` stays `blocked` until paid tier & `X_BEARER_TOKEN` are approved).
   - While Gate 1 remains closed, only offline `SYNTHETIC` fixture snapshots are used and must retain the `SYNTHETIC DATA — DEMO FIXTURE` ribbon.
2. **Run Refresh Orchestrator (when authorized)**
   - Trigger via `/operator` manual Refresh button or CLI:
     ```bash
     python scripts/cli.py refresh --synthetic-fixtures
     ```
   - Confirm automatic zip backup succeeded in `backups/` (retains last 5 archives outside `data/`).
   - Verify the promoted `last_good` snapshot ID and SHA-256 manifest seal.
3. **Inspect Validation, Quarantine & Mirror Triggers**
   - Check `/operator` quarantine queue for any `VR-01`..`VR-21` flags.
   - Check `/mirror` for any corridor pairs exceeding the `10.0%` symmetric difference trigger.
   - Check `/evidence` for any `stale`, `missing`, `confidential`, or `incompatible_currency` records.
4. **Generate the Frozen Briefing & Companion Exports**
   - **Via CLI (recommended for reproducible release archives):**
     ```bash
     python scripts/cli.py export-briefing \
       --snapshot-id <SNAPSHOT_ID> \
       --generated-ts 2026-12-27T00:00:00Z \
       --output data/exports/briefing_<SNAPSHOT_ID>.html

     python scripts/cli.py export-csv \
       --snapshot-id <SNAPSHOT_ID> \
       --bom --include-caveats-header \
       --generated-ts 2026-12-27T00:00:00Z \
       --output data/exports/trade_<SNAPSHOT_ID>.csv

     python scripts/cli.py export-json \
       --snapshot-id <SNAPSHOT_ID> \
       --generated-ts 2026-12-27T00:00:00Z \
       --output data/exports/trade_<SNAPSHOT_ID>.json
     ```
   - **Via Localhost API (`http://127.0.0.1:8000`):**
     - HTML Briefing: `GET /api/briefing/html`
     - Filtered CSV: `GET /api/exports/csv?bom=true&include_caveats_header=true`
     - Filtered JSON: `GET /api/exports/json`
   - Note: `include_reexports` defaults to `false` (Q15). Pass `--include-reexports` (CLI) or `?include_reexports=true` (API) only when re-export analysis is explicitly requested.

---

## 2. Pre-Distribution Verification Checklist

Before sharing an exported briefing with the maintainer or research stakeholders (Q5: offline HTML file + localhost demo):

- [ ] **Exact Snapshot Pin:** Section 14 displays the expected `snapshot_id` and `manifest_sha256`.
- [ ] **Provenance Ribbon Correct:** Synthetic fixtures unmistakably show the muted-ochre `SYNTHETIC DATA — DEMO FIXTURE` banner at the top of the page (and in print output).
- [ ] **All 14 Sections Present:** Numbered `01` through `14` and linked in the Table of Contents.
- [ ] **Zero External Dependencies:** Briefing renders completely offline with network disabled; Apache ECharts 5.6.0 is embedded inline with no CDN `<script>` or `<link>` URLs.
- [ ] **Evidence Labels Intact:** `OBSERVED`, `CALCULATED`, `ESTIMATED`, `INTERPRETATION` (and `SYNTHETIC` where applicable) badges render on sections.
- [ ] **Re-export Separation Confirmed:** Section 07 lists excluded re-export / re-import rows separately from Section 02 direct totals.
- [ ] **Mirror Basis Unadjusted:** Section 08 keeps FOB and CIF separate with `>= 10.0%` triggers highlighted in crimson.
- [ ] **CSV Formula-Injection & Encoding Check:** If distributing CSV for Excel on Windows, verify `--bom` (UTF-8-BOM `EF BB BF`) and `--include-caveats-header` were enabled.
- [ ] **Zero Secrets / Local Paths:** No API keys, tokens, or `.env` values appear anywhere in the exported files.

---

## 3. Offline Viewing & Printing to PDF

- **Offline viewing:** Open the `.html` file directly in any modern browser (Chrome, Edge, Firefox, Safari) by double-clicking it — no local server, Python environment, or internet connection is required.
- **Interactive charts:** Hover over any bar in the Trade Trends, Top Reporters, or Mirror Comparison charts to inspect exact values. Charts resize automatically when the browser window changes width.
- **Printing / Saving as PDF:**
  1. Click the **Print / Save PDF** button in the top-right header (or press `Ctrl+P` / `Cmd+P`).
  2. Choose **Save as PDF** (recommended paper size: **A4 Portrait**, default margins).
  3. Built-in `@media print` rules automatically:
     - Hide interactive header buttons (`.no-print`).
     - Switch dark header ink to crisp black-on-white for clean paper reproduction.
     - Insert a page break after the Table of Contents and prevent mid-section splits (`break-inside: avoid`).
     - Preserve the ochre `SYNTHETIC` warning banner if present (`print-color-adjust: exact`).

---

## 4. Reproducibility Seal & Byte-for-Byte Verification

Given the same frozen `snapshot_id`, versioned repository configs, and fixed `--generated-ts`, the briefing HTML, CSV, and JSON generators are **deterministic** — regenerating the artifacts produces identical SHA-256 checksums.

To verify an archived briefing later:
```bash
python scripts/cli.py export-briefing \
  --snapshot-id <SNAPSHOT_ID> \
  --generated-ts <ORIGINAL_GENERATED_TS> \
  --output /path/to/verify.html

sha256sum /path/to/original.html /path/to/verify.html
```
Both SHA-256 hashes must match exactly.
