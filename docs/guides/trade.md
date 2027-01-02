# Trade history and coverage

[Documentation](../README.md) · [Project home](../../README.md)

## Monthly history and local research

`scripts/cli.py refresh-history --allow-live --start-year 2010` builds the HS6 panel. The default start year comes from `config/app.yaml`. Use `--cn8` for the separate 2022-onward Eurostat subtype series. The API retains each reporting source and valuation. A national declaration takes priority over UN Comtrade on the same reporter, partner, month, HS6 and direction. Exporter declarations, including zero, take priority over reverse import mirrors. Equipment and processing codes require explicit selection on the overview.

The national job defaults to US Census and Japan e-Stat. Use a new `--vintage vYYYYMMDD_HHMMSS --seed-active` to copy the active national files once. Reuse that name for successive `--start YYYY-MM --end YYYY-MM` slices. Completed months are skipped after a Parquet row-count check. Only one writer should use a given stage at a time. Example for the first slice follows.

```bash
python3 scripts/refresh_national.py --allow-live --reporters US JP --vintage "$V" --seed-active --start 2022-01 --end 2022-12
```

Each month checkpoints its manifest after all product requests complete. US requests use three concurrent workers by default with staggered starts. Set `--census-workers 1` for serial requests. Review excluded rows and missing months before adding `--promote` on the final slice. Promotion checks for imports and exports per requested reporter and replaces the national pointer. An active vintage cannot be edited. Restart the API after promotion.

Use Comtrade for **HK and SG bilateral history** on loopback. The separate `--reporters HK` diagnostic saves World totals outside the panel. It cannot be promoted. The optional `--reporters SG --max-pages 8` diagnostic stops before a ninth page, without checkpointing a truncated month. Re-exports stay separate.

Japan uses distinct [export](https://www.customs.go.jp/yusyutu/2026_01_01/data/j_85.htm) and [import](https://www.customs.go.jp/tariff/2026_04_01/data/j_85.htm) schedules. The API resolves existing Japanese subcodes at read time. Export suffix 100 describes mounting status only. Other RAM cannot support an SRAM estimate. Generic Flash cannot support a NAND estimate. [TPEx monthly revenue](https://data.gov.tw/dataset/56510) supplies Phison 8299 in thousands of TWD.

## Weekly archive controls

Run the weekly workflow on main. It restores encrypted inputs and leaves production pointers unchanged. The modern CN8 step uses the 58 months from January 2022 through October 2026. It checks 313,205 numeric rows and 824 unallocated import rows against bilateral HS6, then checks all 986 monthly mix cells and a digest of the full sorted declarations. The controls come from the recovered 00045 archive. No dashboard login is needed.

To review a mismatch, use the original monthly files from `v20270101_112546_cn`. Verify their manifest hashes before running `declaration_digest(db, paths)` and `mix_digest(production_mix(db, paths))` from `scripts.weekly_cn8` with those 58 paths. Compare changed keys, native values, quantities and FX before accepting any revised baseline. Never update the controls from a failed reconstruction alone.

The Japanese step uses `python -m scripts.review_japan all --weekly-archive --stage-partners` in the restored workspace. The optional candidate requires the original monthly FX file and the frozen partner inventory. Review `japan-candidate/verification.json` inside the encrypted results for native codes, yen, excluded groups, source hashes and World comparisons. A matching exclusion digest establishes partner keys and counts only. Review the new declaration amounts separately before any release.

## Taiwan reference checks

Use manually downloaded [International Trade Administration commodity definitions](https://data.gov.tw/dataset/5971) and [Customs Administration national totals](https://data.gov.tw/dataset/6053). Preserve the source CSV under the ignored data directory. These checks do not access GA30 or change an active vintage.

```sh
python scripts/audit_taiwan.py 5971 data/raw/trade_tw_customs/5971.csv
python scripts/audit_taiwan.py 6053 data/raw/trade_tw_customs/6053.csv
```

The default accepts UTF-8 with or without BOM. Use `--encoding cp950` for a confirmed CP950 file. Each JSON report identifies the publisher, source link, OGDL licence and file digest. Preserve those fields when retaining a report.

For 5971, keep the original bytes including the trailing whitespace line. The reader interprets an empty end date or `9999999` as an unspecified end. Use the validity dates on the exact code and retain its check digit. Parent headings can have later start dates than their children. A catalogue start date alone cannot establish the first month of reported trade.

- Dataset 5971 lists definitions for HS 854232 and 852351, including historical entries, with inclusive validity dates. The script checks for six 11-digit DRAM and SRAM codes listed together in the [30 October 2023 Gazette, entries 387–392](https://gazette.nat.gov.tw/EG_FileManager/eguploadpub/eg029204/ch04/type3/gov31/num14/images/Eg01.pdf#page=39). Missing codes on that date return exit code 1 for review. Presence alone does not verify the description or establish coverage for other dates. Check the names against the [Customs 10-digit list](https://portal.sw.nat.gov.tw/APGQ/Download?fileName=note_10_E.pdf#page=289) before use. No values are assigned to these definitions.
- Dataset 6053 covers all goods and all destinations. Its thousand-TWD values are converted to individual TWD for reconciliation only. Check exports against domestic exports plus re-exports, imports against imports excluding re-imports plus re-imports, and the balance against exports less imports. Any residual, missing component or interior month gap returns exit code 1 for review. A rounding residual alone does not establish an error.
- Neither file establishes bilateral memory trade. The general Taiwan adapter rejects unverified production rows. Synthetic fixtures remain available for tests. Verify a separate bilateral source and its rights before building a panel.

## Restricted Comtrade research

`scripts/refresh_asia.py --include-china` stages subscription observations under `data/asia`. Each monthly flow and commodity is reconciled against the World row within 1%. Other Asia, nes and confidential amounts are in `flagged.parquet` and never mapped to Taiwan. Use `scripts/audit_ingest.py --vintage VINTAGE` to repeat the audit. Unmatched means no opposite-flow declaration for the same product, month and reversed pair. Same-revision matches do not establish equivalent valuation. A missing company or empty requested reporter fails the standalone audit. `scripts/serve_local_preview.py --vintage VINTAGE` serves the research overlay on loopback only. Never publish its outputs.

## Globe and bilateral coverage

The monthly chart keeps the first selected endpoint above the baseline. Direct
arc selection uses ascending ISO-3 order. Net and gross are unavailable when
either direction lacks a product in the observed basket. The exporter takes
precedence even at zero. Importer-only rows are labelled as mirrors.

The history corridor response includes `coverage` for the requested product
filter across all loaded dates. Each row describes one reporter, flow, product,
source and revision. Reporter spans include all partners. Pair spans and month
counts refer only to the requested partner. An observed span can have gaps.
Small economy markers use the projected land area and the current filtered
reporter or partner evidence. Point-only anchors use the
[Google country coordinates](https://developers.google.com/public-data/docs/canonical/countries_csv).

Run `python scripts/audit_pairs.py --root data` against active HS6 and/or national
panels. This offline inventory uses the configured economy universe, excludes
self-pairs and counts all seven products separately. Under the ignored audit
directory it writes a directed pair/product index, sparse monthly observations,
a reporter calendar and a coverage summary. Join the two directions to inspect
all four possible declarations. A missing month has unknown value. Compare
the reporter calendar with publication evidence before diagnosing a missing
download. Counts of zero observed months do not establish zero trade.
The inventory reports unknown country codes surviving panel validation and
exits unsuccessfully when they occur. Keep audit outputs out of public bundles.

## Collected coverage API

The read-only routes under `/api/coverage/` take one HS6 code (default
`854232`). The scope is the active panel. Dates measure observations in
that panel and say nothing about the earliest possible official publication.

* `summary` counts observed directed pairs and reporting economies.
* `countries` lists reporter, flow, source and classification spans.
* `matrix?origin=DE&offset=0&limit=50` pages through ISO2 pairs in code
  order. Omit origin for all economies. The maximum page size is 500.
* `pair?origin=DE&destination=US` includes every calendar month in the
  loaded history, even if the selected product has no rows. Activity flags
  describe exports or imports with any partner for that product. Direct
  declarations take precedence, including explicit zero. Reverse the two
  ISO2 parameters to check the opposite flow.
* `gaps` accepts the same pair and lists missing sides, classification
  mismatches and unequal same-revision amounts. Import minus export is a
  raw USD difference. Check valuation and timing before inferring an error.
* `revisions` groups observations by HS revision and source. Vintage
  identifiers distinguish releases. These counts do not track restatements
  between vintages.

## Corridor calendar and comparability

The corridor response includes the requested HS6 codes in `products`. Its
`periods` array enumerates the inclusive calendar, even for months without
declarations. The sparse `rows` array retains reported zeros. A month counts
as comparable when the selected evidence covers every product in both
directions with one known HS revision. Evidence can include mirror fills.
A partial bar represents only the products with observations.

The corridor's longest-history control uses the earliest and latest pair
observations across selected products. It leaves the globe's dates unchanged.
Full-period product detail separates HS revisions. A revision break interrupts
the net line and suppresses a combined net and mirror percentage. For a
single revision, the mirror comparison uses only exporter and importer
declarations with matching known revisions. These checks do not harmonize
valuation bases.

## Expanding Japan beyond memory ICs

The default Japan request remains HS 854232 for compatibility with existing
vintages. Select `jp_all_products=true` in the data workflow to batch the
seven HS6 groups into the existing e-Stat commodity dimension. In smoke mode
this checks Japan alone, using the last selected month for each distinct
export/import table pair. For example, the following checks December 2020,
December 2025 and October 2026.

```bash
gh workflow run data.yml --ref main -f mode=smoke -f start=2017-01 -f end=2026-10 -f jp_all_products=true
```

For an expanded release, use the same switch with `mode=release` and the
full requested national window. An encrypted checkpoint supplied with
`resume` retains verified US panels. Japan months without all seven codes in
both directions are fetched again. Missing product codes in the source
metadata or missing flows after normalization stop the expanded release for
review. They do not establish zero trade. Existing active files are untouched.
The equivalent offline orchestration flag is `--jp-all-products` on
`scripts/refresh_national.py` with a staged vintage. Live pulls require
the official API authorization and the explicit live flag.

## Investigating gaps after a pair audit

`scripts/audit_pairs.py` checks both declarations for each directed pair,
HS6 and calendar month between the first and last loaded observations.
The universe uses the configured ISO2 roster throughout and includes periods
before some entities reported separately. Treat it as an inventory of what
the dashboard can display. Historical eligibility and official publication
still require source evidence.

Under the private audit folder, use the following files together.

* `declaration_calendar.parquet` partitions every month, product and flow into
  reported, partner absent and reporter absent. Reported zeros are a subset
  of reported values. The three counts must sum to N × (N − 1).
* `bilateral_coverage.parquet` counts the same categories by directed pair
  and product. These totals are independently checked against the calendar.
* `observations.parquet` retains each nonempty pair month. For an absent
  side, look up the exact month, product, flow and reporting economy in
  `reporter_calendar.parquet`. An entry means other partners were observed
  (`partner_absent`). Otherwise the reporter has no loaded declaration for
  that combination (`reporter_absent`). Both amounts remain unknown.
  The coverage pair endpoint returns these statuses independently for
  exports and imports, including when neither side reported.
* `review_signals.parquet` includes one-sided observations, incompatible or
  unknown revisions and same-revision dollar differences over the configured
  symmetric percentage threshold. Compare 200 × |X − M| / (|X| + |M|).
  Two zeros give an undefined percentage. Different valuation bases are
  marked separately. Timing and re-export explanations require investigation.
* `review_queue.parquet` ranks up to 25 cases per HS6 and comparison category.
  Same-revision cases rank by absolute dollar gap. Other cases rank by the
  larger available amount, which is an exposure measure. Never sum these
  amounts as missing trade.
* `review_context.parquet` lists both declarations for the preceding, flagged
  and following calendar months. Each row keeps its own source, HS revision
  and valuation. A null amount means no observation in this audit. Where
  active CN8 or national detail exists, the leading native code and its share refer only
  to that declaration. Overlapping windows repeat observations. Do not add
  them together or infer timing effects from adjacent values alone.

National workflow builds check every staged panel against the expected
month set and compare the number of declarations surviving normalization
with the manifest before release. An unexpected file, unresolved geography
or a lost declaration stops the build. Mirror investigation signals alone
do not establish a source error. No private queue is added to release data.

## US and Japan World totals

New national checkpoints retain `world_checks` in each monthly manifest
entry. The comparison uses native currency and the same reporter, month,
flow, HS6, source and valuation. Explicit World totals take precedence over
their national subcodes. If only subcodes exist, all observed bilateral
child codes must be represented before the World sum is used. Regions,
unresolved partners and unverified residual codes never enter this sum.

A difference above 1% or nonzero bilateral trade against an explicit World
zero blocks the new checkpoint. Two reported zeros match without computing
a percentage. An absent total or incomplete set of World subcodes leaves
the comparison unverifiable. Historical checkpoints without retained World
evidence are labelled `legacy_unverified`. Neither kind counts as verified.
The release audit rechecks the retained bilateral amounts against Parquet.

## Exploring coverage in the dashboard

Open **Data Sources & Downloads → Coverage**. Select one HS6 product and
search for either economy by localized name or ISO2 code. The matrix supports
both `origin` and `destination` filters and excludes self-pairs. **Reverse**
checks the opposite flow. The denominator is the entire loaded calendar.
A month with both declarations counts once toward observed months. The
reporter history table shows the latest loaded dates by source and revision,
without claiming that a later official publication is unavailable.

Choose a route to inspect monthly declaration amounts, valuations and
source identifiers. **Review only** includes one-sided and absent months,
unknown or incompatible revisions and gaps above the configured symmetric
threshold. A dash denotes an undefined comparison, including two zeros.
JSON exports contain the current matrix page or every month of the
selected direction. Restricted local previews disable both exports.

## Investigating EU reporting gaps

After each successful publication watch, `comext-gaps.yml` rechecks missing EU
reporter months using narrower queries and a separate JSON-stat decoder.
Run manually with `gh workflow run comext-gaps.yml --ref main -f watch_run=RUN_ID`.
In `comext-gaps.json`, `no_reporting_control` means the comparison has no
observations from any EU reporter for that month, flow and product.
`source_empty` requires a matching control reporter and no returned value.
Neither status establishes zero trade.

For controlled gaps, `eu_mirror` lists the other 26 EU reporters by outcome.
A missing export is compared with imports naming that economy, and vice versa.
Positive and explicit zero reports are separate. A missing partner within an
observed reporter differs from a reporter with no observations. Each mirror
query has a response digest and each reporter is compared with the publication
watch. Changed comparisons, ambiguous Greek aliases, control mismatches and
unexpected direct observations fail the review. Mirror evidence is limited to
EU reporters and never overwrites the original gap or enters totals here.

## Different release months by reporter

For a release, `end` is the US endpoint and the default for Japan. Supply
`jp_end` to set a different Japan endpoint. The CLI equivalent is
`--end 2026-10 --jp-end 2026-11`. Each reporter has its own expected
month set. A checkpoint outside either window fails validation. The
Japan-only seven-product smoke probe uses the Japanese endpoint.

The December 25, 2026 e-Stat publication identifies November
[exports](https://www.e-stat.go.jp/en/stat-search/database?statdisp_id=0004049306)
as detailed and [imports](https://www.e-stat.go.jp/en/stat-search/database?statdisp_id=0004049326)
as provisional at nine digits. The monthly manifest preserves this reviewed
status. Update the reviewed status and rebuild the affected month when a
new edition supersedes it. An absent flag is not a finality guarantee.
A month reported by one economy cannot establish global completeness.

## Reviewing national aggregates and excluded partners

Run `gh workflow run world.yml --ref main -f month=2026-10` to investigate
one historical month. This diagnostic never changes an active vintage.
It sums bilateral declarations in native currency by flow and HS6. For
US Census it also requests the HS6 total without either country dimension,
following the [Census API guide](https://www.census.gov/foreign-trade/reference/guides/Guide_to_International_Trade_Datasets.pdf).
Japan uses explicit World rows when present in the e-Stat response.

Review the seven-day `national-review` artifact for signed differences
as a percentage of the World total and excluded native codes and labels.
The embedded status describes totals available in the original partner
query. The diagnostic fails on discrepancies over 1%, positive amounts
against zero totals, missing bilateral evidence with a known total, or
source errors. An unavailable total is reported separately and cannot prove
reconciliation. Excluded labels may be overlapping regions or confidential
buckets. Verify their definitions before adding country mappings.

The October 2026 review identified 18 US and 11 Japanese partner labels
missing from name-based matching. Aliases require a matching reporter,
source, native code and name. See [Census Schedule C](https://www.census.gov/foreign-trade/schedules/c/countrycodes.html)
and [Japan Customs country codes](https://www.customs.go.jp/toukei/sankou/code/country_e.htm).
Kosovo maps to the dashboard's XK. Japan code 523 remains separate from
Spain pending a territorial aggregation decision. Regional totals stay out
of bilateral sums.

Set `remap_partners=true` when rebuilding an earlier national checkpoint.
The release runner recollects months with an older or absent partner mapping
version. Months already rebuilt with the current version can resume after
an interruption. Use the accepted ready artifact as the comparison baseline.

## Independent Japan commodity comparison

For a complete national release run
`gh workflow run japan-totals.yml --ref main -f release=52924306112 -f year=all`.
Use a single year for diagnosis. This reads only the Japanese bilateral
panels from a successful encrypted release and checks them against the
[Japan Customs Values by Commodity series](https://www.customs.go.jp/toukei/info/tsdl_e.htm).
The source IDs in `jp_world.py` refer to fixed files for 2017–2025 and the
November 2026 [export](https://www.e-stat.go.jp/en/stat-search/files?stat_infid=000040552095)
and [import](https://www.e-stat.go.jp/en/stat-search/files?stat_infid=000040552096)
editions. November imports are provisional. Match source editions before
interpreting revisions.

The job checks cumulative values and direction before comparing HS6 sums
in yen. It publishes source digests, exact-match flags and signed percentage
differences only. A missing control or a difference exceeding 1% fails
the comparison. It cannot promote a vintage or deploy a service.
