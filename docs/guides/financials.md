# Company financials and filings

[Documentation](../README.md) · [Project home](../../README.md)

## Company comparisons in nominal USD

The financial table displays USD. Expanded evidence retains filing units.
The context refresh stores daily Federal Reserve Board H.10 quotes retrieved
via the Federal Reserve Bank of St. Louis [FRED](https://fred.stlouisfed.org/)
series [DEXKOUS](https://fred.stlouisfed.org/series/DEXKOUS),
[DEXTAUS](https://fred.stlouisfed.org/series/DEXTAUS),
[DEXJPUS](https://fred.stlouisfed.org/series/DEXJPUS) and
[DEXUSEU](https://fred.stlouisfed.org/series/DEXUSEU). Invert the first
three daily quotes before averaging. EUR is already USD per euro.

Multiply flows by the mean available USD per currency unit over the fiscal
period. Use explicit filing dates when provided. Otherwise use the stated
month, calendar YTD, or three or twelve months ending at the reported month
end. Balance sheet items use the last quote within the closing month, at
most four days before period end. A flow series must also start within four
days of the period start and have no gap over five days. Missing FX leaves
the USD comparison unavailable. A reported zero stays zero. Ratios and
inventory days are calculated in original units.

The manual financial-fx.yml workflow creates a local reference file for
older snapshots. Place financial_fx.json at the root of the local data
directory. Embedded context rates take precedence. No API request triggers
a network rate lookup.

Taiwan income statements use the same parser in both context and disclosures.
TWSE amounts in thousands become TWD once. Q1–Q3 remain cumulative and Q4
is annual. The API and release comparison normalize the older 旺宏, 華邦電 and
南亞科 revenue rows in memory. Equivalent records share one display entry.
Different values, scopes, currencies or reporting periods remain separate.
The exchange output date identifies a snapshot and may differ from the
original announcement date. Phison stays on the TPEx feed.

National matches require the same month, reporter, partner, flow and product.
A new historical observation is an addition. A missing observation is a
removal even if its earlier amount was zero. Changes in source, classification,
valuation or currency suppress the dollar delta. The comparison distinguishes
a revised native amount from a USD conversion change exceeding half a cent
with unchanged native value. Read the panel and detail reports separately
because they describe overlapping trade.

Financial metrics match on source, company, start and end period, metric,
basis and unit. An absent financial row, a withdrawn value and a reported
zero are distinct. Financial changes require review since rolling source
windows can expire. There is no automatic inference of a restatement.

A release resumed from a completed dashboard artifact compares with that
artifact before activating the national pointer. Missing national observations
or ambiguous keys stop release creation. A partial checkpoint has no complete
comparison baseline. In that case compare with the last accepted release
separately before deployment. The workflow logs aggregate counts only and
does not put private change files in the public bundle. Use the offline
command for persistent, row-level review.

## Phison monthly disclosures

The issuer identifier is `8299` on the TPEx market. The disclosure refresh
uses [TPEx OpenAPI](https://www.tpex.org.tw/openapi/) first, followed by
the original CSV published in [Taiwan dataset 56510](https://data.gov.tw/dataset/56510)
when JSON is unavailable or lacks a usable issuer record. A duplicate
issuer stops the lookup. A mainboard row cannot supply the OTC observation.
A reported zero is valid. The monthly figure is scaled from thousands of
Taiwan dollars to TWD and remains separate from cumulative and quarterly
accounts. The selected record retains its own source URL. Coverage stores
the outcome of each attempted format, even when neither yields a record.

Run `gh workflow run tpex.yml --ref main` for a keyless check from GitHub
Actions. The check records issuer, period, format status and unit only. It
does not promote a vintage or publish the source payload.

## Issuer-specific SEC comparisons

Amazon’s [annual cash flow statement](https://www.sec.gov/Archives/edgar/data/1018724/000101872426000004/amzn-20251231.htm)
shows gross property and equipment purchases separately from sale proceeds
and incentives. Only Amazon can use PaymentsToAcquireProductiveAssets as a
fallback for that line. The dashboard subtracts gross purchases in its FCF
calculation. Amazon uses net purchases in its own reconciliation. Check the
reported quarterly and annual amounts before accepting a new vintage.
Do not apply the same mapping to other issuers without verifying their
cash flow statements. Never subtract cumulative values across a tag change.

ASML accepts legacy SalesRevenueNet and Revenues in EUR on Form 20-F.
Check against total net sales in the [2017 filing](https://www.sec.gov/Archives/edgar/data/937966/000093796618000007/a2017integratedreportbased.htm).
Both issuer rules reject conflicting duplicate values within an accession.
Prior accessions remain available for review.

The watch report includes coverage by issuer, frequency and metric. Inspect
latest dates, age, matched counts and missing revenue intervals. A matched
latest period may still have historical gaps. Flow dates must match both
ends. Balance sheet dates match only the end. The age warnings use the same
annual and quarterly review thresholds as the issuer watch. Missing values
have unknown age. These are coverage indicators, not publication deadlines.
Legacy comparison snapshots require a new successful watch before staging.

## Equipment spending and filing checks

[Lam Research's 2026 Form 10-K](https://www.sec.gov/Archives/edgar/data/707549/000070754926000037/lrcx-20260628.htm)
combines capital expenditure and intangible assets. Keep this broader measure
and the cash left after it in separate series. They do not fill equipment-only
CapEx, FCF or intensity gaps. Applied Materials uses ordinary CapEx. Match
each fiscal quarter to the cash flow statement and subtract consecutive
cumulative amounts only under the existing date and concept checks.

Run `python scripts/reconcile_financials.py CONTEXT.json CONTROLS.csv`
against a local candidate. The CSV header is
`company,source,basis,metric,start,period,unit,scope,expected,precision,reference`.
Use exact ISO dates, source labels, nominal amounts and the original HTTPS
filing link. Set precision to the reporting increment in nominal units
(1000000 for amounts rounded to millions, 0 for exact values). Differences
up to half that increment are within rounding tolerance. For differences
between rounded totals, allow for both rounding errors. The script exits
nonzero for missing, ambiguous, unverified or mismatching controls. A match
only establishes numerical agreement within that scope. Review accounting
tags, amendments, cash definitions and the source documents independently.
Keep local control files and results outside Git.

## Taiwan exchange disclosure history

The disclosure refresh merges TWSE and TPEx observations with the existing
active manifest and can recover missing periods from an accepted data root
via `--baseline`. The release workflow passes its baseline when supplied.
The observation key contains issuer ID, basis, fiscal period and metric.
Monthly sales, cumulative income and balance sheet dates stay separate.

The coverage status and record count describe the current response.
The history and retained counts include earlier snapshots. A record marked
retained keeps its prior retrieval timestamp. An unchanged value can be
reported again without adding a revision. Corrections require a newer
source date and retain earlier amounts and dates. A conflicting or invalid
history aborts the refresh before replacing the active file. This protects
newly observed periods and cannot restore prior months missing from all
available snapshots.

## Financial interval checks

The encrypted weekly.json report includes company_coverage for configured
filing issuers. Annual, quarterly, cumulative, monthly and closing balance
observations stay separate. The six required manufacturers retain their
presence check. A combined Sandisk and Western Digital label cannot satisfy
either company. Other missing issuers remain visible without blocking trade
checks. A known issuer with monthly revenue alone has no quarterly coverage.

The gap count measures discontinuities between observed quarterly revenue
intervals within a source, scope and unit. It cannot detect missing years
before or after the observed range. Each annual or quarterly revenue interval
lists flow metrics without an unambiguous match on both dates. Balances need
the same end date. Noncurrent debt alone does not satisfy total debt.
Missing means unavailable for this comparison, even when the metric exists
in another source or is inapplicable to an issuer. Review unspecified scopes
before comparing firms. Counts are observations, never sums of issuer values.

SEC income statement quarters use an explicit three-month amount when
available, including a fiscal year-end period in a 10-K. Otherwise Q4 can
be calculated as fiscal-year flow less nine-month flow using the same
concept, fiscal year, start date, currency and compatible accession dates.
Conflicting comparative amounts block subtraction. The calculation preserves
both inputs. No quarter is calculated by subtracting balances or percentages.
A ratio combining two derived flows requires matching input filings and
intervals. The first SEC watch with concept version 4 refreshes older caches.

## Korean consolidated accounts

The opt-in context refresh requests Samsung Electronics and SK hynix from
the configured start year, subject to the 2015 floor in the
[OpenDART single-company statement guide](https://opendart.fss.or.kr/guide/detail.do?apiGrpCd=DS003&apiId=2019020).
Each completed business year adds four requests per issuer. An authorization
or quota stop leaves the remaining DART jobs unrequested. Check the
unavailable list for those stops and report-specific gaps such as status 013.

Use the consolidated income statement or comprehensive income statement
concept `ifrs-full_ProfitLoss` for group net income. Keep profit attributable
to owners or minority interests separate. The Q4 calculation covers revenue,
gross profit, operating income and net income when the annual statement and
the nine-month cumulative field agree on the identifiers below. A negative
difference is a loss or decline in the cumulative amount and may include
year-end adjustments. The calculation does not establish a reported Q4 value.

For Q2 and Q3, the income statement's current amount is the three-month
figure. Store the explicit cumulative field separately under year to date.
For interim cash flows after Q1, require an explicit cumulative amount.
Never use the unqualified current amount as a standalone quarterly cash
flow. Compute a quarter only from adjacent cumulative periods with matching
issuer, year, consolidated scope, account, unit, source and vintage. Q4 uses
annual less nine months. Keep signed purchases for audit and subtract their
magnitude from operating cash flow for FCF. The source link targets the
current report. The calculation displays both filing numbers. The report
code and receipt number do not establish an original publication date.

The [SK hynix newsroom](https://news.skhynix.com/en/) releases for FY2024 and FY2025
each include an annual table and a separate fourth-quarter table. Read the
period from the first amount column in each KRW billion table. Keep the
reporting basis in the uniqueness key because both periods end in December.
Do not infer a period from the publication year or treat comparison columns
as new filings. A Q4 newsroom value and a calculated OpenDART Q4 value are
two sources for comparison and must never be added together.

## Kioxia annual history

With EDINET configured, context refresh uses [Kioxia IR announcements](https://www.kioxia-holdings.com/ja-jp/ir/news.html)
as search hints for the 2025 and 2026 annual submissions. It searches the
June filing window through July 5 for later years. The list response must
confirm issuer E35948, annual report type 120, submission day, March year
end and an available report. Setting JP_EDINET_DOCUMENT_ID explicitly
restricts the refresh to that document. Earlier annual filings and
amendments outside this window require separate verification.

Use only consolidated yen values. Previous fiscal year dates can anchor
Prior1YearDuration. The consolidated IFRS table on page 2 of
[report S100YJ18](https://disclosure2dl.edinet-fsa.go.jp/searchdocument/pdf/S100YJ18.pdf)
also identifies March 2022 through March 2026. The reviewed mapping applies
to that report alone. Preserve month precision unless a filing establishes
a day. Never invent an amount when the CSV lacks a comparative. Group
overlapping disclosures by metric, basis, scope, unit and fiscal month.
Retain the latest dated figure and link the earlier evidence. Reject
conflicting year ends and ambiguous filing order.
