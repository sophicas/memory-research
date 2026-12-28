# Keyless Asian trade panel

`src/memory_intel/orchestration/asia.py` builds an auditable, local-only panel
from the official UN Comtrade public preview API.  It uses HTTP 200 responses
only and keeps each response plus its `.meta.json` checksum under
`data/raw/trade_un_comtrade/<vintage>/`.  Parsed data live separately under
`data/asia/<vintage>/trade.parquet` and are never merged into the active
snapshot.  The builder does not write `data/asia/active.txt`, so promotion can
be reviewed independently.

## Scope and fields

The initial reporter set is Hong Kong (`HK`), Japan (`JP`), Korea (`KR`),
Malaysia (`MY`), Singapore (`SG`), and Thailand (`TH`).  Products are HS6
`854232` (memories), `852351` (solid-state non-volatile storage), and `847330`
(parts and accessories of machines).  HS6 is the maximum detail of this
keyless endpoint.  DRAM, NAND, and HBM cannot be separated reliably at HS6.

For a global comparison, the CLI also accepts `AU`, `CA`, `IN`, `MX`, `NZ`,
`TW`, `US`, and `VN`.  These optional reporters remain separate from the
default Asia panel.  China is deliberately omitted while the project’s blocked
source review is unresolved.

The panel has one row per `month`, reporter, bilateral ISO-2 partner, HS6,
flow, and classification revision.  `usd` is Comtrade `primaryValue`.  `kg`
is `netWgt` where supplied and positive, while `kg_estimated` records the
source estimate flag.  Quantity and its native unit are retained as `qty` and
`qty_unit` when weight is unavailable.  `W00` World, `S19` Other Asia nes, and
other UN area aggregates are excluded from bilateral rows.  No missing month is
represented as a zero.  Re-exports are not mixed into gross exports.

## API limits and resumability

The public preview accepts one period and one HS6 per request and returns at
most 500 records.  `scripts/refresh_asia.py` first calls `getDA` to skip months
with no published dataset.  A `--vintage` rerun reuses checksum-validated raw
artifacts and safely continues after interruption.  A response reaching 500
records is listed in `manifest.json` as truncated and must not be presented as
complete until split or reviewed.

The API documentation and license agreement require attribution and prohibit
automated downloading, redistribution, publication, or commercial exploitation
without prior written UNSD permission.  This artifact is therefore retained for
local personal research and should not be copied to Cloud Run or a public
dashboard until written permission and the source-term review are complete.

## Query contract

`load_asia(data_root)` returns the promoted vintage, coverage and raw metadata
links.  `query_asia(data_root, reporter, hs6, flow, partner='')` returns
`series=[(month, revision, usd, share_pct, usd_per_kg)]` and
`partners=[(partner_code, latest_value, prior_year_same_month_value)]`.
Missing weight produces a null unit value rather than an invented conversion.
