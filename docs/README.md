# Memory Intelligence documentation

[Project home](../README.md) · [Command-line tools](../scripts/README.md) · [Tests](../tests/README.md)

## Guides

| I want to… | Open |
| --- | --- |
| Run the dashboard or find a page, component or API | [Codebase and local development](guides/codebase.md) |
| Trace a corridor, check customs totals or investigate missing months | [Trade history and coverage](guides/trade.md) |
| Compare issuers, currencies and reporting periods | [Company financials and filings](guides/financials.md) |
| Review publication changes, revised data or policy outages | [Publication monitoring and revisions](guides/monitoring.md) |
| Prepare a release, check credentials or stage a bundle | [Release preparation and deployment](guides/deployment.md) |

## Methodology

- [Formulas](methodology/formulas.md) cover trade, concentration, valuation and financial calculations.
- [Observation schema](../schemas/observation.schema.json) defines native fields and accepted quality states.
- [Validation rules](methodology/validation.md) describe VR-01 through VR-21 and quarantine handling.
- [English and Chinese glossary](methodology/glossary-en-zh.yaml) contains the dashboard terms.

## Sources

- [API directory](sources/api-directory.md) lists sources considered during the initial review. Check [current source configuration](../config/sources/) for implementation status.
- [Licensing decisions](sources/licensing.md) distinguish collection, retention and publication rights.
- [Deferred sources](sources/deferred-sources.md) records rejected and unverified leads.
- [Japanese customs schedules](sources/japan-memory-schedules.md) explain how memory codes differ by flow and year.

The [catalogue reader](../src/memory_intel/api/catalog_reader.py) loads the validation table, glossary and deferred sources at runtime. Keep those files in the deployment bundle. Use lowercase names with hyphens for new guides and reserve `README.md` for directory indexes.
