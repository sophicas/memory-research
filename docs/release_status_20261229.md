# Release status — 2026-12-29

## Scope completed

- Preserved the promoted REAL_PARTIAL Wave 1 snapshot and closed Gate 1. Active snapshot remains snap_20261228_214526_804193.
- Added a long-horizon Eurostat Comext history panel with immutable raw sidecars, ECB EUR/USD conversion, paired VALUE_IN_EUROS and QUANTITY_IN_100KG, and resumable refresh-history CLI. The UI is at /history and remains separate from the promoted snapshot.
- Added official-company disclosure loading with TWSE MOPS and SK hynix newsroom data. Records retain native currency, period basis, publication date, source URL and retrieval timestamp. SEC EDGAR, Open DART and EDINET remain key-required when credentials are absent.
- Added an official policy timeline for EU Publications Office, the Dutch Gazette and Korean MOTIR. Events retain source URL, retrieval time, jurisdiction, document identifier and HTTP status evidence. US Federal Register/BIS is recorded unavailable after TLS failure.
- Added a keyless UN Comtrade Asia/global adapter and tests. Comtrade data remain local-only because preview terms prohibit redistribution without written UN permission. No Comtrade rows are joined to the dashboard or deployed bundle.
- Kept the navy/slate consulting visual system, added bilingual history labels, and avoided Europe as a default global proxy. Historical analysis is reporter-anchored and exposes bilateral partners directly.
- Added route-level direction and metric context to the globe and 2D map. Arcs are multi-partner, direction-labelled and omit unmapped fallback coordinates.

## Verification

- Frontend build npx tsc --noEmit and npm run build passed after the history page was added.
- Targeted disclosure, policy, Asia and history tests were run. Full pytest -q is required after final merge of every new test file.
- Chromium local app was reused in one visible window. /history loaded at 127.0.0.1:8765 with no page errors in the verification script.

## Remaining blockers and decisions

- Cloud Run deploy is blocked by PERMISSION_DENIED because the authenticated account cannot deploy with end-user credentials. Existing revision remains untouched.
- GitHub push may still be blocked by the available account's 403 permission. Do not alter origin/main or draft PR #17. If push remains denied, create a review patch/archive containing the local commit range.
- Wave 2 US Census, Korean KOSIS and Japan e-Stat pulls remain key-required. No credentials were present.
- SEC, DART and EDINET coverage remains key_required. TWSE and SK hynix rows are real and labelled REAL_PARTIAL.
- UN Comtrade Asia data are intentionally local-only pending written redistribution permission.
- History can be resumed from its immutable vintage after upstream TLS errors. The old active pointer is never changed until integrity checks pass.

## Data integrity notes

- Missing quantities stay null. Unit values use matched value and quantity only.
- No synthetic row is promoted or shown as real. Sources must report HTTP 200 and is_synthetic false.
- Do not commit .env, credentials, raw data, backups, instruction files or local skill files.
