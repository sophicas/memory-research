# Global Memory Industry Intelligence System · 30 December 2026

The dashboard update is [670c5b4](https://github.com/sophicas/memory-research/commit/670c5b44256c04a42b1c268df290fde13f4d056a) on `feat/full-orca-sync-20261229`. It includes the other contributor’s work through `3684ea5`. The release branch and Cloud Run were unchanged.

## What changed

- Overview shows the selected period, directional estimate, exporter and import-fill shares, and exporter concentration. Empty snapshot status counts were removed. The combined HS6 scope includes products outside memory, especially 847330.
- The globe displays leading routes until an economy is selected. Small territories retain clickable dots. Selection shows a flag. Flows off clears arrows. Zoom reaches 10×. The compact fullscreen layout keeps the globe usable on landscape phones.
- Line details opens a bilateral panel with a perspective switch, signed net exports, monthly product values and previous-period comparisons. Matched Comext CN8 entries explain part of the HS6 parent. They never increase the total. HBM cannot be identified separately.
- Chart windows change only the local plot. Page filters control headline numbers. Duplicate full-range badges were removed from History, Overview and Industry. The Chinese History screen was verified with January 2017 through February 2026 selected.
- Industry uses the latest available peer disclosure per company and reporting basis. Memory segment margins, inventory days and HBM capacity are collapsed proposals without sample values.
- The Python-only Windows startup path still has its compiled frontend. Shared chart controls and browser-test configuration replace duplicated UI and local test setup.

## Evidence and limitations

The last local checks passed 286 Python tests and 14 Edge Playwright tests. The production build passed. The Python run emitted a Starlette TestClient deprecation warning. Browser tests used the isolated synthetic fixture on port 8108. The local research preview on port 8000 was separately checked at 1440×900. The final rebase added one upstream documentation change only. Hosted CI and physical clean Windows 10/11 installation are separate checks.

The dashboard can run with a synthetic base snapshot and separately sourced historical panels. Synthetic observations carry no research weight. Local history, context, CN8 files, disclosure records and UN preview data do not travel with Git. The local preview vintage was v20261229_092251. Its Korean coverage stops in December 2025. Comparing continuous reporters avoids interpreting a coverage break as a collapse in trade.

## Remaining research work

1. Direct Census HS10 and Japanese HS9 require rights review, Gate 1 and configured credentials in the executing environment. The source catalogue is larger than the implemented adapter set. Repository secret names do not establish local availability.
2. Japan’s six table IDs and monthly selection logic have offline tests. Actual Japanese metadata, revision status, units, country aggregates and reconciliation remain unverified. No live pull was promoted.
3. The World Bank refresh failed during TLS negotiation. The previous context snapshot remains active. Taiwan open data and company segment mapping remain incomplete.
4. China Customs, X and DRAMeXchange remain blocked. Gate 1 and live ingestion remain off. UN Comtrade preview redistribution still requires written permission. Glossary approval remains pending.

## References

- [Active checklist](docs/15_active_work_checklist.md)
- [Measurement rules and Japanese table IDs](docs/14_measurement_and_coverage.md)
- [Source catalogue and API priorities](docs/14_additional_country_verification_apis.md)
- [Original gap audit](docs/13_completion_and_research_gap_audit.md)
- [Setup and synthetic demo](README.md)

The separate local review ZIP contains this report, the measurement notes and checklist, plus two screenshots of the synthetic fixture. It contains no credentials, runtime datasets, raw previews or backups.
