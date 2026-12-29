# Active Work Checklist

Updated 2026-12-30. This checklist tracks the current local worktree. It does not authorize Gate 1, Cloud Run deployment or redistribution of local UN Comtrade previews.

## Current interaction work

- [x] Keep the globe as the primary map with dark space backdrop.
- [x] Keep hover details for a corridor line.
- [x] Click a corridor line to pin a corridor breakdown panel.
- [x] Show both directions when a reciprocal route exists.
- [x] Show reported value, export/import shares, coverage months and exporter/mirror amounts.
- [x] Close the pinned corridor panel without changing country selection.
- [x] Preserve country click selection and line inspection behavior.
- [x] Verify at 1440x900 with the browser suite.

## Corridor research tools

- [x] Add a compact monthly corridor trend chart inside the pinned panel.
- [x] Add product-scope rows to the pinned panel when multiple HS6 scopes are selected.
- [x] Add a mirror-balance indicator with an explicit unavailable state.
- [x] Add a route export action for the selected corridor, preserving provenance and date range. Disabled for local preview data.
- [x] Switch economy perspective with exports above zero, imports below and net exports in white. Hide the net when matching coverage is missing.
- [x] Reconcile 2025-11 through 2026-10 CHN–USA HS854232 with the local monthly rows. Both directions have 12 months.
- [x] Check apparent drops against consistent reporting coverage. The early 2024 trough is absent in the current local series. From December 2025 to January 2026, the 29 continuous reporters rose from $7.68B to $7.75B while Korea coverage ended.
- [x] Show reporting changes in the Overview tooltip. Verified January 2026 at 1440×900. KR lost a series and CY and MT added series.
- [x] Compare with the preceding equal-length period only for matching month, HS6, direction and exporter or import-fill coverage. Verified CHN–USA for November 2025 through October 2026. KOR–CHN has insufficient coverage for this window.

## Chart and globe controls

- [x] Use the same controls across Overview, Trade, Briefing, Industry and History charts. Keep local chart windows independent from the page totals.
- [x] Toggle series, change line/bar presentation, enlarge, reset and select actual date endpoints within the loaded range.
- [x] Filter rankings, matrix axes, composition, CN8 categories, indicators and company peers. Keep CN8 shares based on all declarations.
- [x] Use the newest available company disclosure per peer for the selected basis.
- [x] Show small markers for hard-to-select economies. Show a larger ring for any selected economy. Verified on localhost with Hong Kong, Macao and Singapore visible by default and Korea appearing only when selected.

## Globe and monthly product inspection

- [x] Draw a local flag when selecting a dot and remove it on deselection. Clicked Singapore twice and checked both states. Checked nearby Hong Kong and Macao flags together at 10×.
- [x] Extend zoom to 10× and keep Flows off during country selection and camera movement. Verified that the overlay has no painted pixels when disabled.
- [x] Filter displayed directions by minimum USD value, two-way coverage, mutual leadership, partner dependence or source of the declaration. Pinned panels retain the opposite direction for context.
- [x] Inspect the chosen month's HS6 product values in both directions, with a full-period option. Pin a month using the chart or dropdown.
- [x] Show EU CN8 memory detail only for matching Comext declarations. Checked Germany–US for October 2025 and verified the detail disappears for October 2019.
- [x] Collapse filters in small fullscreen views. At 844×390 the globe now has 342 pixels of height.

## Data integration queue

- [ ] US Census HS10 needs approved rights, Gate 1, local credentials and a detailed code mapping. The current HS6 preflight does not prove HS10 coverage.
- [x] Identify six Japanese commodity tables and test year, month measure and HS9 selection offline. See [source IDs and metadata requirements](14_measurement_and_coverage.md#japan-commodity-by-country-tables).
- [ ] Validate actual Japanese getMetaInfo dimensions and totals. Source rights review, Gate 1 and a configured local key remain pending.
- [ ] Keep Korea Customs, China Customs, X API and DRAMeXchange blocked under the rights log.
- [ ] Refresh World Bank annual proxies. HTTPS handshake failed on the local machine. Retained the prior context snapshot and its 41 financial records.
- [ ] Keep Taiwan OGDL, SIA and WSTS information isolated from numeric customs totals.

## Readability review and cleanup

- [x] Remove duplicate chart date badges that continued displaying the full period after changing chart dates.
- [x] Replace empty status counts with trade coverage shares. Keep actual validation warnings visible.
- [x] Move industry reference links after the analysis and put proposed research views behind a disclosure.
- [x] Remove unused mapping packages and consolidate browser-test configuration.
- [x] Include the upstream source catalog and check candidate status separately from active ingestion.

## Verification queue

- [x] Frontend production build.
- [x] Python test suite including the January 2026 coverage change, reporting-source switch and prior-window totals.
- [x] Full Playwright browser suite after corridor click interaction.
- [x] 1440×900 local visual review. Pinned Korea–China panel fits without scrolling. Production build, 286 Python tests and 14 browser tests passed, including selection and removal of country markers.
