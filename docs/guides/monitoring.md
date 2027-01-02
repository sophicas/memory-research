# Publication monitoring and revisions

[Documentation](../README.md) · [Project home](../../README.md)

`GET /api/industry/mix` returns HS 854232 subcodes and separate export proxies. `GET /api/context` supplies monthly indicators, filing metrics, policy, news citations and nearby hazards. The risk screen uses magnitude 4.5, daily precipitation of 100 mm or maximum wind of 90 km/h as investigation thresholds. They are not evidence of lost capacity. Quarterly flow facts exclude cumulative interim amounts. Calculated free cash flow uses operating cash flow less capital expenditure. The debt measure covers noncurrent long-term debt.

## Comparing national releases and financial revisions

To compare two extracted dashboard data roots offline, run
`python scripts/compare_releases.py <previous-data-root> <current-data-root>`.
Each root needs the active national and context pointers and their associated
files. A new private folder under `data/audit/revisions/` holds the summary,
HS6 and native-code Parquet changes, and separate financial and disclosure
changes in JSON Lines. Financial records with a changed scope have no
numerical delta. Refilings and changed supporting evidence with unchanged
amounts are flagged separately.

The disclosure comparison reads each available disclosures/active.json.
It matches issuer ID, basis, dates and metric, then checks currency, source,
scope and units before computing a delta. The summary distinguishes retained
Taiwan records from a new TPEx response and reports the latest Phison month.
The offline command and staged candidate check reject lost Taiwan records,
changed reporting bases, regressed source dates and corrections without the
prior value in the revision chain. The weekly historical comparison reports
such losses for review because the pinned archives predate retention.
Absent manifests on both sides provide no coverage evidence. Malformed
manifests or ambiguous records fail validation.

The weekly job restores the pinned Japanese extension from artifact
18395829438, checks the archive digest and each shard, and stages a fresh
national tree alongside a copy of the verified EU HS6 archive. The original
inputs stay separate. The first 120 Japanese months (2007–2016) require
HS 854232 in both directions. All 119 months from January 2017 through
November 2026 require seven products in each direction. The earlier checks
use archived declarations and do not imply a fresh e-Stat World comparison.
Two verified CN8 archives supply 144 months of detail through December 2021.
The weekly comparison checks the 733,292 detail rows against 216,435 HS6
declarations by month, reporter, partner and flow, excluding historical AN.
CN8 from 2022 onward still needs the corresponding production archive.

## Monitoring publication changes

`publications.yml` checks seven separate HS6 series daily at 01:15 UTC for the last four
completed months and Sundays at 03:30 UTC for twelve. Run manually with
`gh workflow run publications.yml --ref main` or add `-f weekly=true`.
The check uses Eurostat Comext for all 27 EU reporters, US Census HTS10
and Schedule B, and Japanese e-Stat nine-digit declarations. It tracks
854232, 852351, 847330, 848620, 848690, 847150 and 847180 independently.
Equipment and server proxies never contribute to IC totals. Each comparison
uses native currency and groups by reporter, flow, product and month.
Counts include source aggregates and serve only as publication evidence.

The Actions summary shows the latest observed imports and exports for each
source and product, change counts and any Japanese table gaps. Japanese
release notes describe the status at the cited publication date. A revised
value alone cannot establish finality. Years without a verified table
are excluded from comparison and retain their prior state until expiry.

The `publication-watch` artifact contains counts and SHA-256 digests in
`state.json` and an issue list in `report.json`. First observations establish
a baseline. The original `reporter/flow/month` keys identify 854232.
Other products use `hs6/reporter/flow/month`. A new observation replaces a previously empty slot. A revised
digest requires investigation, including any change in partners. Missing
observations do not imply zero. A lost slot or unavailable source fails the
check and the next run uses the last successful baseline. An initial empty
response for a single month can reflect publication lag. The latest observed
month may cover only some reporters. Review new and revised slots before
running the corresponding backfill. This check does not promote vintages,
replace the full pair audit or deploy.

## Financial revisions and context candidates

`financials.yml` runs daily at 01:15 UTC. Its `financial-watch` artifact
compares SEC values, filing accessions and supporting evidence independently.
The first run after the history expansion refreshes legacy HTTP validators.
Use a successful run from the expanded parser for candidate staging.

For each supported concept, currency, form and fiscal interval, the parser
retains all qualifying periods returned by Company Facts. The latest filing
supplies the analytical value. Expand an issuer in Industry to inspect earlier
filings, SEC filing dates, forms and accounting tags. These dates refer to
the filings available in the source and may follow earnings announcements.
Prior disclosures never enter totals or carry over to calculated metrics.
A changed accession with the same value counts as a refiling. The watch
reports evidence changes separately when the latest value and accession
are unchanged. A changed comparative figure alone cannot establish a formal
restatement. Check amendments and financial statement notes before drawing
that conclusion.

For SEC operating cash flow and capital expenditure, a reported standalone
quarter takes precedence. With no such figure, subtract adjacent cumulative
Q1, Q2, Q3 or full-year values with the same fiscal year and start, unit,
issuer and concept. Both filings must have dated, stable amounts. A changed
comparative, ambiguous interval, negative implied CapEx or unmatched
quarter leaves a gap. Standalone intervals span 84–98 days. Calculated
quarters expose both inputs in Industry. Quarterly FCF requires matching
filing chains for cash flow and CapEx. A new watch is required before
staging because older snapshots lack the input digests.

Missing observations fail the watch. Staging also rejects lost accessions
from previously tracked filing histories. Legacy snapshots without filing
history retain the old out-of-window preservation rule. Review stale revenue
dates and unexplained losses before staging.

After reviewing a successful run on main, use
`gh workflow run context-candidate.yml --ref main -f watch_run=RUN_ID`.
This workflow checks fresh SEC facts against the selected comparison and
the pinned accepted context in run 52886202677. It retains non-SEC data and
older fiscal periods with their original provenance. A changed candidate
produces an encrypted `verified-context` artifact. No candidate is generated
for an unchanged comparison against the accepted snapshot. Update the pinned
archive, digest and member path together when the accepted baseline changes.
Deploy only owner-approved major releases after local acceptance and CI.

## Policy history during source outages

Local policy refreshes read the active timeline before fetching. Release
builds use the accepted policy file in the resumed ready artifact. When the
accepted policy timeline differs from the national checkpoint, supply
`-f policy_run=52886202677` alongside `-f resume=52911520211` for the first
follow-up to that deployment. Use a successful ready run containing the
approved timeline while those artifacts remain available. A checkpoint alone
does not supply an accepted timeline.

The source and document ID identify a document. Fresh documents replace
older versions, including date corrections. Documents absent from the latest
response retain their original vintage and retrieval time. Inspect
`retained.counts` and `unavailable` in the policy JSON before promotion.
A complete outage leaves the local pointer unchanged and fails the refresh.
Release packaging requires all four policy sources. An incomplete response
is evidence of a gap in retrieval, never proof that a rule was withdrawn.
