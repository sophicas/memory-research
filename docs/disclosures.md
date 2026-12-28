# Company disclosures

`scripts/refresh_disclosures.py` acquires a bounded company-financial snapshot.
It currently uses two public, official keyless sources.

- TWSE MOPS Open Data (`t187ap06_L_ci`, `t187ap07_L_ci`, `t187ap05_L`) for Nanya Technology (`2408`) and Winbond Electronics (`2344`). The endpoints were checked at refresh time and returned HTTP 200. Income and balance values are published in thousands of TWD and are converted to whole TWD with `unit: TWD`. Monthly and YTD bases remain separate.
- SK hynix's issuer newsroom WordPress API (`/en/wp-json/wp/v2/posts`) for the reported KRW tables. The refresh filters the official HTTP 200 response to financial-results posts, takes the first period column in each reported table, and keeps quarterly and annual bases separate. Values are converted from reported billions to whole KRW with `unit: KRW`. Open DART REST remains a separate source family and requires `KR_DART_API_KEY`, so it is reported as `key_required` when absent.

SEC EDGAR requires a truthful `SEC_USER_AGENT` identifying the operator and an email. No contact value is guessed or committed. EDINET requires a local subscription key and document ID. These sources are surfaced as `key_required` with zero records when credentials are unavailable. Western Digital and Sandisk remain separate because the flash business separated in 2025.

## Snapshot contract

The read-only `load_disclosures(root: Path)` function returns `schema_version`,
`vintage`, `data_label`, `records`, and `coverage`. `root` is the data folder,
usually `Path("data")`. `records` carry source URL, retrieval timestamp,
source/export date, filing ID when present, native currency, unit, period basis,
and scope. The loader rejects malformed rows and URLs containing credential
parameters. A missing or invalid pointer fails closed to `UNAVAILABLE`.

The refresh command writes the active manifest atomically at
`data/disclosures/active.json` and stores newly fetched raw responses under a
new `data/raw/disclosures_twse_<vintage>/` directory. It never writes keys.
