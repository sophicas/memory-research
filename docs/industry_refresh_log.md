# Industry dashboard verification log

The baseline is branch feat/wave1-rebased-on-remediation at b766cef and Cloud Run revision 00007-x9j. The verified candidate is snap_20261228_214526_804193. The active pointer was promoted locally after validation. The original snapshot snap_20261228_211347_4db58f is retained for rollback.

## Scope and reproducibility

The candidate retains SingStat T010001 and Taiwan CBC BP01M01 from v_20261228_210259. The new Comext DS-045409 vintage v20261228_214142 contains 12 official HTTP 200 JSON-stat responses, with six reporters per request, three HS codes and four months. Each response contains both value and mass. Rows use native units, with conversion in the derived layer. Context vintage v20261228_214619 contains four FRED downloads and Taiwan TWSE income statements. These are separate from trade totals.

- Run `python scripts/cli.py refresh-eu --allow-wave1-keyless` with an existing real partial snapshot containing the required SG and FX vintages. This builds an unpromoted candidate. It reuses SG and FX, so it cannot extend the period on its own. Use `--products 854232,852351` for the narrower scope.
- Run `python scripts/cli.py refresh-context --allow-live` to retrieve the separate context series. Never substitute missing observations. Retain the raw artifacts and their metadata outside Git.
- Run `python scripts/cli.py pull-wave2 --month 2026-10 --product 854232` to check the local .env and pull raw candidates when keys, source rights and global gates allow. Confirm the e-Stat table and dimensions before specifying --japan-table. No automatic promotion.
- Use the Overview product filters for comparable totals. The core basket stayed at $40,583,326,894.88. HS 847330 adds $26,247,640,749.78 of computer parts including non-memory components. This changes coverage, not growth. The combined gross value of $66,830,967,644.65 counts reported imports and exports. Do not interpret this as worldwide revenue, unique shipments, or net balance.

## Integrity findings

The old 339 counted 170 valid matches and 169 incompatible product matches. All lacked USD comparisons because the engine received only normalized observations. Valid comparisons now use derived canonical dollars and treat kg and 100kg as compatible mass bases. On the expanded basket 260 pairs are valid, 223 cross the 10% threshold, 518 combinations are incompatible and 9,404 records are unmatched. The original two-product view has 170 valid pairs.

Rows increased from 5,991 to 9,933, with 100% USD coverage in both snapshots. There are 8,993 valid derived unit values before aggregate exclusion. The chart uses only valid bilateral observations and weights by mass. Unit values reflect mix and are not spot prices. The original 4,634 quarantines were 4,570 unmapped geography codes and 64 unknown national product codes. ISO aliases and explicit aggregate handling resolve the geography issue. Remaining product quarantines require reviewed national concordances. Do not automatically map SSD subcodes to memory types. Validation now reports 1,147 issues including 860 non-positive mass warnings and 223 mirror discrepancies.

## Access and review log

- Initial automated approval review blocked the bounded ingestion override and active pointer change. The user subsequently approved the live run and verified candidate promotion. Both persistent Gate 1 flags remain false. Source-specific restrictions and the PR 17 draft remain unchanged.
- During the earlier snapshot run, CBC direct TLS negotiation failed; in the 2026-12-29 read-only live smoke check, `GET https://cpx.cbc.gov.tw/API/DataAPI/Get?FileName=BP01M01` returned HTTP 200 (`text/plain; charset=utf-8`, 132,145 bytes). The registered parser has offline orientation tests; no data files were overwritten during the smoke check. The old SG and FX raw response sidecars were absent from the deployed archive; only their retained snapshot vintages are available here.
- No US_CENSUS_API_KEY, DATA_GO_KR_SERVICE_KEY or JAPAN_ESTAT_APP_ID in the checkout. The keyed CLI stops before networking. Source-rights signoff is still required for general automated ingestion.
- SEC_USER_AGENT, KR_DART_API_KEY, JP_EDINET_API_KEY and a verified JP_EDINET_DOCUMENT_ID were unavailable. Verify DART corp codes and EDINET annual consolidated filing before use. The active local policy timeline (`data/policy/p20261228_230745_872610.json`) now contains 11 real EU/NL/KR events (`EU`: 4, `NL`: 4, `KR`: 3); during that earlier pull US BIS/Federal Register failed with TLS `UNEXPECTED_EOF_WHILE_READING`. In the 2026-12-29 read-only smoke check, `https://www.federalregister.gov/api/v1/documents.json?per_page=1` returned HTTP 200 (`application/json`, 2,288 bytes), and HK CSD 2-step session cookie flow (`https://tradeidds.censtatd.gov.hk/` → `/api/get`) returned HTTP 200 (`header.status.code=0`). No export controls were inferred from news. The active disclosures store (`data/disclosures/active.json`) now contains 31 `REAL_PARTIAL` records (SK hynix: 15, Nanya Technology: 8, Winbond Electronics: 8). FRED utilization is an industry proxy, not company fab capacity.
- Chinese navigation, headings, map controls and industry views are available. Detailed explanations, source terminology and some controls remain English. Human glossary review is outstanding.
- The GitHub account reported read-only access during preflight. No alternate branch, fork or PR was created.

## Local checks

Python suite passed 242 tests with one Starlette deprecation warning. TypeScript and Vite builds passed with a large-bundle warning. Chromium rendered the overview at widths of 1440, 1024, 768 and 390. The 120-route view included six reporter hubs and no polar endpoints. Country selection removes the overview cap. Netherlands alone returned 301 mapped routes. Adding Germany produced a union of 548. Geometry without an official map match is skipped. Click a listed route for emphasis and click again to clear it.
