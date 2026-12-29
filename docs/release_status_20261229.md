# Release status — 2026-12-29

## Scope completed

- Preserved the promoted REAL_PARTIAL Wave 1 snapshot and closed Gate 1. Active snapshot remains snap_20261228_214526_804193.
- Added a long-horizon Eurostat Comext history panel with immutable raw sidecars, ECB EUR/USD conversion, paired VALUE_IN_EUROS and QUANTITY_IN_100KG, and resumable refresh-history CLI. The UI is at /history and remains separate from the promoted snapshot.
- Added official-company disclosure loading with TWSE MOPS and SK hynix newsroom data. Records retain native currency, period basis, publication date, source URL and retrieval timestamp. SEC EDGAR, Open DART and EDINET remain key-required when credentials are absent.
- Added an official policy timeline for EU Publications Office, the Dutch Gazette and Korean MOTIR. Events retain source URL, retrieval time, jurisdiction, document identifier and HTTP status evidence. US Federal Register/BIS is recorded unavailable after TLS failure.
- Added a keyless UN Comtrade Asia/global adapter and tests. Comtrade data remain local-only because preview terms prohibit redistribution without written UN permission. No Comtrade rows are joined to the dashboard or deployed bundle.
- Added Eurostat CN8 detail for DS-045409, locally cached as `v20261229_114117_cn` with 313,205 rows for 2022-01 through 2026-10. Overview renders separate DRAM, Flash, SRAM and Other Memory buckets with the CN8 vintage shown.
- Kept the navy/slate consulting visual system, added bilingual history labels, and avoided Europe as a default global proxy. Historical analysis is reporter-anchored and exposes bilateral partners directly.
- Added route-level direction and metric context to the globe and 2D map. Arcs are multi-partner, direction-labelled and omit unmapped fallback coordinates.

## Verification

- Frontend build `npm --prefix frontend run build` passes.
- Full `pytest -q` passes with 271 tests.
- Localhost snapshot prewarming reduced health response time from about 3.8 seconds cold to 0.16 seconds after restart.
- Targeted disclosure, policy, Asia and history tests were run. Full pytest -q is required after final merge of every new test file.
- Chromium local app was reused in one visible window. /history loaded at 127.0.0.1:8765 with no page errors in the verification script.

## Remaining blockers and decisions

- Cloud Run remains live at revision `memory-intel-dashboard-00028-xdz` and serves the promoted `REAL_PARTIAL` snapshot. A deployment attempt from the current branch was rejected before build because the account lacks `serviceusage.services.enable` for Artifact Registry. No live revision changed.
- GitHub pushes are currently succeeding on `feat/full-orca-sync-20261229`; the branch is kept separate from `origin/main`.
- Safe bundle command: `python scripts/prepare_cloud_run_bundle.py --output <temporary-directory>`. Cloud Run deployment still requires a maintainer or project administrator to enable Artifact Registry/Cloud Build or grant `serviceusage.services.enable`.
- Wave 2 US Census, Korean KOSIS and Japan e-Stat pulls remain key-required. No credentials were present.
- SEC, DART and EDINET coverage remains key_required. TWSE and SK hynix rows are real and labelled REAL_PARTIAL (`data/disclosures/active.json`, 31 records).
- UN Comtrade Asia data are intentionally local-only pending written redistribution permission.
- Live read-only keyless HTTP smoke checks (2026-12-29, no `data/` writes): HK CSD `trade_hk_csd` 2-step session cookie flow returned HTTP 200 (`header.status.code=0`, 1 record for `202610` HS `854232`); CBC `fx_cbc_twd` (`BP01M01`) returned HTTP 200 (132,145 bytes); US Federal Register API v1 (`documents.json?per_page=1`) returned HTTP 200 (2,288 bytes).
- History can be resumed from its immutable vintage after upstream TLS errors. The old active pointer is never changed until integrity checks pass.

## Data integrity notes

- Missing quantities stay null. Unit values use matched value and quantity only.
- No synthetic row is promoted or shown as real. Sources must report HTTP 200 and is_synthetic false.
- Do not commit .env, credentials, raw data, backups, instruction files or local skill files.
