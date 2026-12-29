# Reading the memory dashboard

## What the shares measure

The EU panel reports declared customs value. The denominator is the total for the selected direction and available CN8 rows in the date window. Intra-EU movements, re-exports, processing and repeated border crossings can make that value diverge from chipmaker sales. Missing declarations are not zeroes. The local detail panel spans January 2022 to October 2026 and has gaps. Never add it to its HS6 parent.

| CN8 under 854232 | Display | Limit |
| --- | --- | --- |
| 31, 39 | DRAM | Capacity bands combined. No separate HBM line |
| 61, 69 | Flash | Cannot infer NAND versus NOR |
| 45 | SRAM | Identified SRAM only |
| 11, 19 | Multi-component and multichip ICs, separately | Package classes are not technology shares |
| 55, 75 | UV EPROM and non-flash EEPROM, separately | Keep separate from Flash |
| 90 | Unspecified ICs | Retain as a residual. Do not allocate proportionally |

Cross-check the vintage-specific product descriptions against the [EU nomenclature](https://eur-lex.europa.eu/eli/reg_impl/2020/1577/oj/eng/pdf#page=625). Treat HS 852351 as downstream solid-state nonvolatile storage and 847330 as broad computer parts. Use neither to estimate chip sales. For national detail, version the mapping by reporter, direction and effective date. Compare children with the same reporter, partner, direction, month and currency at HS6. Flag gaps and excesses before aggregating. Keep mirror declarations on separate sides.

For a different denominator, [Micron’s fiscal 2025 XBRL revenue table](https://www.sec.gov/Archives/edgar/data/723125/000072312525000028/R56.htm) reports USD 28,578 million DRAM and 8,503 million NAND out of 37,378 million. Together they account for 99.2% of this company’s revenue. This cannot be extrapolated to global sales or used to assign unspecified customs records.

## Company universe and sources

- Core suppliers include Samsung Electronics, SK hynix, Micron, Sandisk, Kioxia, Nanya and Winbond. Separate diversified group results from memory segment results. Keep CXMT and YMTC unquantified until verified disclosures are available.
- [Western Digital separated Flash in February 2025](https://investor.wdc.com/news-releases/news-release-details/western-digital-completes-planned-company-separation). Show its HDD results as a comparison. Use [Sandisk’s own filings](https://www.sec.gov/Archives/edgar/data/2023554/000162828025044483/sndk014126-arsa.pdf) for Flash. Never add overlapping predecessor and carve-out periods.
- The [SEC API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) supplies consolidated annual facts using an identifying user agent. For technology splits use the individual filing’s dimensional XBRL or reported table, currency, unit, period and accession. Reconcile to that filing’s consolidated revenue. [Alpha Vantage](https://www.alphavantage.co/documentation/) offers normalized statements but does not replace these checks.
- Korean annual disclosures come through Open DART. SK hynix quarterly figures also use programmatically parsed issuer newsroom tables. TWSE MOPS provides structured Taiwan disclosures. EDINET coverage of Kioxia remains pending.
- Match currency, period, basis, scope, source and accession before computing ratios. Capex here means cash purchases of PP&E. Operating cash flow less capex excludes acquisitions and is not a measure of memory fab investment alone.

## Next useful fields by view

| View | Next addition and check |
| --- | --- |
| Overview | Show CN8 coverage against the identical HS6 slice, and residual share over time. Suppress comparisons across missing months. |
| Trade | Add national-code descriptions, valuation basis, net mass and supplementary units. Compare unit values only for identical units and products. |
| History | Compare year-over-year values on a constant reporter panel. Display changes in reporter coverage. |
| Mirror | Compare FOB exports with counterpart CIF imports and one-month lags. Do not sum them. |
| Industry | Compare FRED production, capacity use, orders and PPI with reported margins. Treat them as broad proxies. Show inventory days only with comparable opening and closing inventory and cost of sales. |
| Evidence and methodology | Show accession, reporting perimeter, vintage, code revision and reconciliation failures. |
| Briefing | Distinguish measured changes from coverage changes. Link approved headline sources separately. |
| Operator | Track stale periods, missing mappings, quota failures and restricted datasets. Keep UN previews local. |

## Local research preview

Run `python scripts/serve_local_preview.py --vintage v20261229_092251` on the research machine. The loopback server reads completed, checksum-verified HS 854232 files at startup. Restart to include new months. The standard server excludes these files. Keep raw responses, derived snapshots and preview results local pending written redistribution permission.

The preview skips incomplete and capped responses, aggregate areas, unreported records and estimated weights. Unspecified Asia is left unassigned. A reporter already supplied by Comext is excluded from the preview throughout the panel. The routes view prefers an export over its paired import in the same month, direction and HS6 category. Declarations retains both. Changing reporter coverage affects totals and can affect year-on-year comparisons. HS6 preview records cannot establish DRAM, NAND or HBM shares.

## Globe route ranking

The globe uses the selected dates and product group. It resolves mirror declarations before adding the monthly HS6 cells for each origin and destination. An exporter-reported zero takes precedence over the matching import. The tooltip separates exporter values and partner imports used to fill gaps. The latter may include freight and insurance.

Each origin contributes its largest positive outgoing route and each destination its largest positive incoming route. Ties at cent precision use the counterpart code in ascending order. A line leading at both ends is shown once. Selecting economies expands the globe to all covered routes involving any selected economy. A shared route appears once. Clearing the selection restores the leading routes. Each percentage uses all covered trade in the indicated direction for the relevant endpoint. Unmapped winners are omitted without promoting a runner-up. These rankings describe the available reporters and dates. Coverage differs between economies and the percentages cannot establish global market shares.

Globe lines retain the directional rule even in the gross declarations view. That view changes the surrounding declaration totals and country shading. The globe always counts matching reports once.

## Monthly comparisons

The chart defaults to consistent coverage if a reporter, HS6 and trade direction combination has missing months. It retains only combinations with a recorded value in every calendar month of the displayed series, including true zeros. Mirror matching is repeated after this restriction so available imports can replace missing exporter series. The chart can also show all reports. The summary cards and globe use all available reports for the selected dates. The consistent series cannot correct gaps within individual partner reports or differences in valuation.

The local preview inspected on 2026-12-30 had four late Korean months from November 2023 through February 2024. They are now included. Korea ended in December 2025 while US and Japanese series extended through October 2026. Treat the break in raw totals as a coverage change. Recheck this comparison when refreshing the vintage.

### Checking Comext detail

Overview compares CN8 declarations with HS6 854232 in shared months by flow,
reporter and partner. Shortfalls and excesses remain separate to avoid cancellation.
Shares use the selected side's CN8 declarations. Identified technologies include
DRAM, SRAM, Flash, UV EPROM and non-flash EEPROM. The DRAM and Flash drilldowns
use the [EU 2025 nomenclature](https://muitine.lrv.lt/public/canonical/1768394379/1490/CN_2025.pdf#page=639)
threshold of 512 Mbit per package. Capacity does not identify HBM or NAND.

## Macro context

The context refresh may include keyless World Bank annual manufacturing value-added growth and GDP growth proxies for China, Japan, Korea, Singapore, Taiwan and the United States. These series are labelled as annual demand proxies in the Industry view and are never joined to customs totals or used to fill missing trade observations.

## Japan commodity-by-country tables

[Japan Customs](https://www.customs.go.jp/toukei/sankou/howto/gaiyou.htm) distinguishes nine-digit commodity codes from summary categories. Cumulative figures and individual months appear together. Use the national 品別国別表 tables for the two directions.

| Coverage used by this project | Exports | Imports |
|---|---|---|
| 2017–2020 | [0003313965](https://www.e-stat.go.jp/dbview?sid=0003313965) | [0003313966](https://www.e-stat.go.jp/dbview?sid=0003313966) |
| 2021–2025 | [0003425293](https://www.e-stat.go.jp/stat-search/database?layout=dataset&query=00200252&statdisp_id=0003425293) | [0003425294](https://www.e-stat.go.jp/dbview?sid=0003425294) |
| 2026 | [0004049306](https://www.e-stat.go.jp/stat-search/database?kikan=00350&layout=dataset&statdisp_id=0004049306) | [0004049326](https://www.e-stat.go.jp/dbview?sid=0004049326) |

The offline planner reads Japanese-language getMetaInfo JSON from the local data directory under `estat_metadata/<table-id>.json`. Keep only the response metadata, excluding credentials and request URLs. With `--japan-table auto`, the candidate pull uses both directions for each year. An individual verified ID selects one direction. Access checks remain in effect.

Each request selects the year, the month's 金額 measure and nine-digit commodity codes sharing the requested HS6 prefix. The partner axis stays open. Missing or ambiguous dimensions stop planning. The table IDs were checked against the official catalog. The planner has been tested on synthetic metadata only. Check the actual classification codes, country aggregates, units, revision status, conversion rates and totals before integration. Never add detailed amounts to the existing HS6 parent.
