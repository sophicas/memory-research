# 03 — Data Dictionary

**Version:** `0.1.0`  
**Status:** Locked (Gate 0 baseline)  
**Schema Alignment:** Draft 2020-12 JSON Schemas in `schemas/` (Phase 1)

Every field below documents all **13 required data-dictionary attributes**:
1. **Field name**
2. **Definition**
3. **Data type**
4. **Allowed values**
5. **Unit**
6. **Null semantics**
7. **Source**
8. **Transformation**
9. **Example**
10. **Validation rule**
11. **Display label**
12. **Sensitivity**
13. **Version**

*(All sensitivity classifications default to `Public` for cleared public trade data or `Internal` for governance/audit/review metadata; `Confidential` is reserved for suppressed source values or private notes.)*

---

## 1. `observation_status` Enum (17 Required States)

All observations and derived indicators must use one of these 17 distinct states.

| # | Enum Value | Display Label | Definition | Hard Rule |
|---|---|---|---|---|
| 1 | `observed_positive` | Observed (+) | Valid numeric observation strictly greater than zero. | Eligible for observed totals. |
| 2 | `observed_true_zero` | True zero | Explicitly reported as zero by the source authority. | Visible and distinct; **never** collapsed with `missing`. |
| 3 | `missing` | Missing | Expected record absent in source response. | **Never** zero; excluded from valid numeric display. |
| 4 | `unreported` | Unreported | Reporter/period known not to report this item. | **Never** zero. |
| 5 | `confidential` | Confidential | Value suppressed or masked by source authority. | Do not impute or expose. |
| 6 | `blocked` | Blocked | Blocked by access restriction (terms, auth, paywall, geo-block). | **Never** classified as `missing`. |
| 7 | `source_error` | Source error | HTTP, API, or parsing error returned by source. | **Never** classified as withholding/`confidential`. |
| 8 | `incompatible_classification` | Incompat. classification | Classification system/revision cannot be aligned cleanly. | Suppress comparable ranking/mirror match. |
| 9 | `incompatible_period` | Incompat. period | Period granularity or alignment is incompatible. | Suppress cross-period aggregation. |
| 10 | `incompatible_product` | Incompat. product | Product scopes are not comparable (e.g., `854232` vs `852351`). | Suppress direct aggregation/mirror match. |
| 11 | `incompatible_currency` | Incompat. currency | Native currency lacks valid period-average FX rate. | **Never** carry FX forward; suppress USD conversion. |
| 12 | `incompatible_unit` | Incompat. unit | Quantity units differ or cannot convert (e.g., `kg` vs `pieces`). | Suppress unit value / quantity mirror comparison. |
| 13 | `estimated` | Estimated | Model- or agency-estimated value (not directly observed). | **Never** silently enters observed totals. |
| 14 | `forecast` | Forecast | Forward-looking projection. | **Never** enters historical observations. |
| 15 | `stale` | Stale | Retained from `last_good` snapshot after failure or `> 15d` lag breach. | Show prominent stale warning badge. |
| 16 | `pending_review` | Pending review | Quarantined by validation/anomaly engine awaiting maintainer review. | Excluded from promoted headline totals. |
| 17 | `rejected_update` | Rejected update | Failed validation or explicitly rejected by maintainer. | Retained only in audit/quarantine trace where permitted. |

---

## 2. `trade_observations_native` (All 36 Required Fields)

Immutable source-native layer keyed by `(source_id, vintage_id, record_hash)`. Derived values **never** overwrite native columns. *(Technical envelope keys such as `observation_id`, `source_id`, `vintage_id`, `raw_artifact_id`, and `record_hash` accompany the 36 contractual fields below.)*

| # | Field name | Definition | Data type | Allowed values | Unit | Null semantics | Source | Transformation | Example | Validation rule | Display label | Sensitivity | Version |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | `reporter_name_native` | Reporter country/territory name as published | `string` | Non-empty text | N/A | Required (non-null) | Source payload | Trim whitespace only | `"Republic of Korea"` | VR-01, VR-05 | Reporter | Public | `0.1.0` |
| 2 | `reporter_code_native` | Reporter code as published by source | `string` | Source code (ISO/M49/national) | N/A | Required (non-null) | Source payload | Preserve leading zeros as string | `"410"` | VR-01, VR-05, VR-20 | Reporter Code | Public | `0.1.0` |
| 3 | `partner_name_native` | Partner country/territory name as published | `string` | Non-empty text | N/A | Required (non-null) | Source payload | Trim whitespace only | `"China"` | VR-01, VR-06 | Partner | Public | `0.1.0` |
| 4 | `partner_code_native` | Partner code as published by source | `string` | Source code incl. `World`, `Areas, nes` | N/A | Required (non-null) | Source payload | Preserve leading zeros as string | `"156"` | VR-01, VR-06, VR-20 | Partner Code | Public | `0.1.0` |
| 5 | `flow_code` | Direction of trade flow | `enum(string)` | `export`, `import`, `re_export`, `re_import`, `unspecified` | N/A | Required (non-null) | Source payload | Map source code to canonical enum | `"export"` | VR-01, VR-09 | Flow | Public | `0.1.0` |
| 6 | `period_key` | Reference time period | `string` | `YYYY-MM` (monthly) or `YYYY` (annual) | Time period | Required (non-null) | Source payload | Normalize to ISO-like string | `"2025-11"` | VR-01, VR-02 | Period | Public | `0.1.0` |
| 7 | `frequency` | Reporting frequency | `enum(string)` | `M`, `A` (`Q` reserved) | N/A | Required (non-null) | Source payload | Map source freq code | `"M"` | VR-01, VR-03 | Frequency | Public | `0.1.0` |
| 8 | `product_code_native` | Native commodity/HS code | `string` | Numeric/alphanumeric code | N/A | Required (non-null) | Source payload | Preserve leading zeros as string | `"854232"` | VR-01, VR-07, VR-21 | Product Code | Public | `0.1.0` |
| 9 | `product_desc_native` | Source-native commodity description | `string` | Free text | N/A | Nullable if omitted by API | Source payload | None (verbatim) | `"Electronic integrated circuits: memories"` | VR-07 | Product Description | Public | `0.1.0` |
| 10 | `classification_system` | Tariff/trade nomenclature system | `string` | `HS`, `HSK`, `CCC`, `HTS10`, `ScheduleB`, `CN8`, `JP_STAT`, `GACC` | N/A | Required (non-null) | Source metadata | None | `"HS"` | VR-01, VR-08 | Classification | Public | `0.1.0` |
| 11 | `classification_revision` | Nomenclature revision year | `string` | `HS2022`, `HS2017`, `HS2012`, `national_YYYY`, `unknown` | N/A | Required (non-null) | Source metadata | None | `"HS2022"` | VR-08, VR-21 | Revision | Public | `0.1.0` |
| 12 | `customs_regime` | Customs procedure/regime if reported | `string` | `general`, `special`, `processing`, `warehouse`, `unspecified` | N/A | `null` = not provided by source | Source payload | None (never guessed) | `"general"` | VR-09, VR-12 | Customs Regime | Public | `0.1.0` |
| 13 | `native_value` | Monetary trade value in native currency | `decimal(20,4)` | `>= 0` or `null` | `native_currency` | `null` = unavailable per `observation_status` | Source payload | Parse numeric; never turn null into `0` | `1245032000.0000` | VR-13, VR-14, VR-15 | Native Value | Public | `0.1.0` |
| 14 | `native_currency` | ISO 4217 currency code of `native_value` | `string` | 3-letter ISO code or `unknown` | N/A | Required if `native_value` non-null | Source payload/meta | Uppercase ISO code | `"USD"` | VR-10 | Currency | Public | `0.1.0` |
| 15 | `source_usd_value` | USD trade value supplied directly by source | `decimal(20,4)` | `>= 0` or `null` | `USD` | `null` = source did not supply USD | Source payload | None | `1245032000.0000` | VR-10, VR-13, VR-14 | Source USD Value | Public | `0.1.0` |
| 16 | `derived_usd_value` | USD value calculated via FX *(persisted in derived table; contract slot retained here for schema completeness)* | `decimal(20,4)` | `>= 0` or `null` | `USD` | `null` = source USD used or FX missing | Derived (`transforms/`) | `native_value * fx_rate_used` | `null` | VR-10, VR-15 | Derived USD Value | Public | `0.1.0` |
| 17 | `fx_rate_used` | Exchange rate used for USD conversion (`1 native = R USD`) | `decimal(18,8)` | `> 0` or `null` | `USD / native` | `null` = no conversion performed | Derived (`fx/`) | Period-average FX lookup | `0.00073120` | VR-10 | FX Rate | Public | `0.1.0` |
| 18 | `fx_source` | Authoritative FX series source | `string` | `ECB`, `BIS`, `none` | N/A | `null` = no conversion performed | Derived (`fx/`) | Populate on conversion | `"ECB"` | VR-10 | FX Source | Public | `0.1.0` |
| 19 | `fx_period` | Reference period of FX rate | `string` | `YYYY-MM` or `YYYY` | Time period | `null` = no conversion performed | Derived (`fx/`) | Exact period match (never carry forward) | `"2025-11"` | VR-02, VR-10 | FX Period | Public | `0.1.0` |
| 20 | `quantity_1` | Primary reported physical quantity | `decimal(20,4)` | `>= 0` or `null` | `quantity_1_unit` | `null` = not reported | Source payload | Parse numeric | `48210.5000` | VR-11, VR-13, VR-14 | Quantity | Public | `0.1.0` |
| 21 | `quantity_1_unit` | Unit for `quantity_1` | `string` | `kg`, `units`, `pieces`, `pairs`, `unknown` | N/A | `null` if `quantity_1` null | Source payload | Canonical unit code (no `kg<->pieces`) | `"kg"` | VR-11 | Qty Unit | Public | `0.1.0` |
| 22 | `quantity_2` | Secondary reported physical quantity | `decimal(20,4)` | `>= 0` or `null` | `quantity_2_unit` | `null` = not reported | Source payload | Parse numeric | `15200000.0000` | VR-11, VR-13 | Secondary Qty | Public | `0.1.0` |
| 23 | `valuation_basis` | Customs valuation basis description | `string` | `customs_value`, `statistical_value`, `fob`, `cif`, `unknown` | N/A | Required (use `unknown` if omitted) | Source metadata | None | `"customs_value"` | VR-12 | Valuation Basis | Public | `0.1.0` |
| 24 | `incoterm_basis` | CIF/FOB trade valuation basis | `enum(string)` | `FOB`, `CIF`, `FAS`, `mixed`, `unknown` | N/A | Required (non-null) | Source metadata | Canonicalize casing | `"FOB"` | VR-12 | CIF/FOB | Public | `0.1.0` |
| 25 | `re_export_indicator` | Flag distinguishing direct exports from re-exports | `enum(string)` | `direct_only`, `re_export_only`, `includes_re_export`, `unspecified` | N/A | Required (non-null) | Source payload/meta | Map native flag | `"direct_only"` | VR-09, VR-12 | Re-Export Flag | Public | `0.1.0` |
| 26 | `source_publisher` | Publishing authority/agency name | `string` | Non-empty text | N/A | Required (non-null) | Source catalogue | Inherited from catalogue | `"Korea Customs Service"` | VR-01 | Publisher | Public | `0.1.0` |
| 27 | `dataset_name` | Official dataset identifier/title | `string` | Non-empty text | N/A | Required (non-null) | Source catalogue | Inherited from catalogue | `"Export/Import by HS Code"` | VR-01 | Dataset | Public | `0.1.0` |
| 28 | `source_url` | Canonical URL or endpoint reference | `string` | Valid `https://` URI or `manual_file` | N/A | Required (non-null) | Source catalogue/adapter | Redact any API key query params | `"https://www.data.go.kr/..."` | VR-01 | Source URL | Public | `0.1.0` |
| 29 | `retrieval_ts_utc` | UTC timestamp when raw artifact was fetched | `timestamp` | ISO 8601 UTC (`...Z`) | UTC | Required (non-null) | Ingestion engine | Generated at fetch time | `"2026-01-15T06:12:44Z"` | VR-01, VR-02 | Retrieved At | Internal | `0.1.0` |
| 30 | `publication_date` | Official release/publication date from source | `date` | `YYYY-MM-DD` | Date | `null` = source did not expose release date | Source payload/meta | Parse ISO date | `"2026-01-10"` | VR-02, VR-16 | Published Date | Public | `0.1.0` |
| 31 | `vintage_id` | Immutable retrieval/release batch identifier | `string` | `vYYYYMMDD_HHMMSS_<short>` | N/A | Required (non-null) | Ingestion engine | Assigned per fetch run | `"v20260115_061244_a1b2"` | VR-01, VR-04, VR-16 | Vintage | Internal | `0.1.0` |
| 32 | `revision_status` | Lifecycle revision status of observation | `enum(string)` | `initial`, `revised`, `provisional`, `final`, `withdrawn`, `unknown` | N/A | Required (non-null) | Source payload/diff | Compare against prior vintage | `"initial"` | VR-16 | Revision Status | Public | `0.1.0` |
| 33 | `licence_status` | Rights clearance state at ingestion time | `enum(string)` | `permitted`, `restricted`, `ambiguous`, `denied`, `unresolved` | N/A | Required (non-null) | Rights checklist | Copied from `config/sources/` | `"permitted"` | VR-01 | Licence Status | Internal | `0.1.0` |
| 34 | `quality_status` | Canonical 17-state observation status | `enum(string)` | 17 `observation_status` values | N/A | Required (non-null) | Ingestion/validation | Determined deterministically | `"observed_positive"` | VR-13, VR-14, VR-15 | Status | Public | `0.1.0` |
| 35 | `validation_flags` | Array of validation rule IDs triggered | `array<string>` | Rule IDs (`VR-01`..`VR-21`) | N/A | Empty array `[]` = clean | Validation engine | Append triggered rule codes | `["VR-15"]` | VR-01..VR-21 | Validation Flags | Internal | `0.1.0` |
| 36 | `notes_caveats` | Human-readable caveats, flags, or regime notes | `string` | Free text | N/A | `null` = no caveats | Source/validation | Append structured warnings | `"Includes re-exports"` | None | Notes & Caveats | Public | `0.1.0` |

*(Additional internal metadata columns stored alongside native rows: `observation_id`, `source_id`, `dataset_id`, `quantity_2_unit`, `is_complete_period`, `raw_artifact_id`, `record_hash`.)*

---

## 3. `trade_observations_derived`

Stored separately from `trade_observations_native` so source-native values are never overwritten. Key fields:

| Field name | Definition | Data type | Allowed values | Unit | Null semantics | Source | Transformation | Example | Validation rule | Display label | Sensitivity | Version |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `observation_id` | Foreign key to native row | `string` | UUID/hash | N/A | Required | Native table | 1:1 join key | `"obs_9f3a..."` | VR-04 | Observation ID | Internal | `0.1.0` |
| `canonical_usd_value` | Best USD value (source USD first, else derived USD) | `decimal(20,4)` | `>= 0` or `null` | `USD` | `null` if missing/incompatible FX | Derived | `coalesce(source_usd, derived_usd)` | `1245032000.0000` | VR-10, VR-13 | Value (USD) | Public | `0.1.0` |
| `usd_value_source` | Provenance of `canonical_usd_value` | `enum(string)` | `source_usd`, `derived_fx`, `unavailable` | N/A | Required | Derived | Tagged during FX step | `"source_usd"` | VR-10 | USD Source | Internal | `0.1.0` |
| `fx_rate_used` | Period-average FX rate applied | `decimal(18,8)` | `> 0` or `null` | `USD/native` | `null` if `source_usd` or missing FX | FX table | Exact period match only | `null` | VR-10 | FX Rate | Public | `0.1.0` |
| `fx_source` | FX authority used | `string` | `ECB`, `BIS`, `null` | N/A | `null` if none | FX table | Lookup | `null` | VR-10 | FX Source | Public | `0.1.0` |
| `fx_period` | FX period matched | `string` | `YYYY-MM`, `YYYY`, `null` | Time | `null` if none | FX table | Never carry forward | `null` | VR-02, VR-10 | FX Period | Public | `0.1.0` |
| `implied_unit_value_usd` | `canonical_usd_value / quantity_1` | `decimal(20,6)` | `> 0` or `null` | `USD / unit` | `null` when suppressed | Derived | See `docs/04` guards | `25824.91` | VR-11, VR-13 | Unit Value | Public | `0.1.0` |
| `unit_value_valid` | Whether implied unit value passed guards | `boolean` | `true`, `false` | N/A | Required | Derived | False if `qty<=0`/missing/unit mismatch | `true` | VR-11 | UV Valid | Internal | `0.1.0` |
| `unit_value_suppress_reason` | Reason unit value was suppressed | `string` | `qty_missing`, `qty_non_positive`, `incompatible_unit`, `no_usd`, `null` | N/A | `null` when valid | Derived | Guard check | `null` | VR-11 | UV Suppress Reason | Internal | `0.1.0` |
| `harmonised_product_id` | Taxonomy node ID | `string` | `config/taxonomy/` IDs | N/A | Required (`unmapped` allowed) | Taxonomy map | Concordance lookup | `"memory_ic_hs854232"` | VR-07, VR-21 | Product Group | Public | `0.1.0` |
| `concordance_version` | Taxonomy concordance version | `string` | Semver | N/A | Required | Taxonomy map | Metadata stamp | `"1.0.0"` | VR-08 | Concordance Ver. | Internal | `0.1.0` |
| `mapping_confidence` | Confidence of product mapping | `enum(string)` | `exact`, `high`, `broad_proxy`, `ambiguous`, `unresolved` | N/A | Required | Taxonomy map | Inherited | `"exact"` | VR-21 | Mapping Conf. | Internal | `0.1.0` |
| `reporter_entity_id` | Canonical geography entity ID | `string` | `config/geography/` IDs | N/A | Required | Geo map | Lookup | `"KOR"` | VR-05, VR-20 | Reporter Entity | Public | `0.1.0` |
| `partner_entity_id` | Canonical partner entity ID | `string` | `config/geography/` IDs | N/A | Required | Geo map | Lookup | `"CHN"` | VR-06, VR-20 | Partner Entity | Public | `0.1.0` |
| `geo_map_version` | Geography mapping version | `string` | Semver | N/A | Required | Geo map | Metadata stamp | `"1.0.0"` | VR-20 | Geo Map Ver. | Internal | `0.1.0` |
| `formula_version` | Version of `docs/04_formula_catalog.md` | `string` | Semver | N/A | Required | Transforms | Metadata stamp | `"0.1.0"` | None | Formula Ver. | Internal | `0.1.0` |
| `calculation_confidence` | Overall derived indicator confidence | `enum(string)` | `high`, `medium`, `low`, `suppressed` | N/A | Required | Transforms | Worst of input statuses | `"high"` | None | Calc. Conf. | Internal | `0.1.0` |

---

## 4. `mirror_comparisons` (Strict 8-Key Join)

A mirror pair is valid **only** when all 8 compatibility keys match:
1. `period_key` (same period)
2. `frequency` (same frequency)
3. `product_equivalence_key` (same product definition)
4. `classification_revision` (same classification version)
5. `direction_reversed` (reporter A's partner == reporter B's reporter, and vice versa)
6. `flow_compatible` (export/re-export vs import interpretation aligned)
7. `quantity_basis_compatible` (same quantity definition basis)
8. `unit_compatible` (comparable physical units)

| Field name | Definition | Data type | Allowed values | Unit | Null semantics | Source | Transformation | Example | Validation rule | Display label | Sensitivity | Version |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `period_key` | Shared period (Key 1) | `string` | `YYYY-MM`, `YYYY` | Time | Required | Both sides | Exact match | `"2025-11"` | VR-02, VR-18 | Period | Public | `0.1.0` |
| `frequency` | Shared frequency (Key 2) | `enum(string)` | `M`, `A` | N/A | Required | Both sides | Exact match | `"M"` | VR-03, VR-18 | Freq. | Public | `0.1.0` |
| `product_equivalence_key` | Shared product scope (Key 3) | `string` | Taxonomy key | N/A | Required | Both sides | Exact match | `"HS2022:854232"` | VR-07, VR-18 | Product | Public | `0.1.0` |
| `classification_revision` | Shared revision (Key 4) | `string` | `HS2022`, etc. | N/A | Required | Both sides | Exact match | `"HS2022"` | VR-08, VR-18 | Revision | Public | `0.1.0` |
| `direction_reversed` | Opposite reporter/partner verified (Key 5) | `boolean` | `true` | N/A | Required | Mirror engine | Check `A.r==B.p & A.p==B.r` | `true` | VR-18 | Dir. Reversed | Internal | `0.1.0` |
| `flow_compatible` | Compatible export↔import flow (Key 6) | `boolean` | `true` | N/A | Required | Mirror engine | Check flow pair | `true` | VR-09, VR-18 | Flow Compat. | Internal | `0.1.0` |
| `quantity_basis_compatible` | Compatible qty basis (Key 7) | `boolean` | `true`, `false` | N/A | Required | Mirror engine | Check basis | `true` | VR-11, VR-18 | Qty Basis OK | Internal | `0.1.0` |
| `unit_compatible` | Comparable units (Key 8) | `boolean` | `true`, `false` | N/A | Required | Mirror engine | Check unit | `true` | VR-11, VR-18 | Unit OK | Internal | `0.1.0` |
| `reporter_obs_id` | Export-side observation ID | `string` | Observation ID | N/A | Required | Derived | Join | `"obs_a1..."` | VR-18 | Exporter Obs ID | Internal | `0.1.0` |
| `partner_obs_id` | Import-side observation ID | `string` | Observation ID | N/A | Required | Derived | Join | `"obs_b2..."` | VR-18 | Importer Obs ID | Internal | `0.1.0` |
| `reporter_value_usd` | Exporter-reported USD value | `decimal(20,4)` | `>= 0` or `null` | `USD` | `null` if unavailable | Derived | Copy | `500000000.0` | VR-18 | Exporter USD | Public | `0.1.0` |
| `partner_value_usd` | Importer-reported USD value | `decimal(20,4)` | `>= 0` or `null` | `USD` | `null` if unavailable | Derived | Copy | `540000000.0` | VR-18 | Importer USD | Public | `0.1.0` |
| `reporter_basis` | Exporter valuation basis | `enum(string)` | `FOB`, `CIF`, `unknown` | N/A | Required | Native | Copy | `"FOB"` | VR-12, VR-18 | Exporter Basis | Public | `0.1.0` |
| `partner_basis` | Importer valuation basis | `enum(string)` | `CIF`, `FOB`, `unknown` | N/A | Required | Native | Copy | `"CIF"` | VR-12, VR-18 | Importer Basis | Public | `0.1.0` |
| `abs_diff_usd` | `A - B` (unadjusted) | `decimal(20,4)` | Any numeric or `null` | `USD` | `null` if either missing | Mirror engine | `A - B` | `-40000000.0` | VR-18 | Abs Diff (USD) | Public | `0.1.0` |
| `sym_pct_diff` | `200 * (A - B) / (\|A\| + \|B\|)` | `decimal(10,4)` | `[-200, 200]` or `null` | `%` | `null` if denom = 0 or missing | Mirror engine | Formula `docs/04` | `-7.6923` | VR-18 | Sym. % Diff | Public | `0.1.0` |
| `historical_deviation` | Deviation vs trailing median mirror gap | `decimal(10,4)` | Numeric or `null` | `% pts` | `null` if insufficient history | Mirror engine | `current - median` | `1.2` | VR-18 | Hist. Dev. | Public | `0.1.0` |
| `exceeds_trigger` | True when `\|sym_pct_diff\| >= 10%` | `boolean` | `true`, `false` | N/A | Required | Mirror engine | Threshold check | `false` | VR-18 | Review Trigger | Internal | `0.1.0` |
| `compatibility_status` | Overall pair compatibility | `enum(string)` | `valid_pair`, `incompatible_*`, `unmatched` | N/A | Required | Mirror engine | 8-key verdict | `"valid_pair"` | VR-18 | Compat. Status | Public | `0.1.0` |
| `caveats` | Notes (FOB-vs-CIF, re-exports, etc.) | `string` | Free text | N/A | Nullable | Mirror engine | Auto-generated | `"Unadjusted FOB vs CIF"` | None | Caveats | Public | `0.1.0` |

---

## 5. `validation_issues` & `quarantine_queue`

| Field name | Definition | Data type | Allowed values | Unit | Null semantics | Source | Transformation | Example | Validation rule | Display label | Sensitivity | Version |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `issue_id` | Unique issue identifier | `string` | UUID | N/A | Required | Validation engine | Generated | `"iss_01..."` | None | Issue ID | Internal | `0.1.0` |
| `rule_id` | Triggered validation rule ID | `string` | `VR-01`..`VR-21` | N/A | Required | Validation engine | Rule tag | `"VR-17"` | VR-01..VR-21 | Rule | Internal | `0.1.0` |
| `severity` | Issue severity | `enum(string)` | `error`, `quarantine`, `warning`, `info` | N/A | Required | Validation engine | Rule config | `"quarantine"` | None | Severity | Internal | `0.1.0` |
| `target_key` | Affected observation or composite key | `string` | Key string | N/A | Required | Validation engine | Key serial. | `"KOR\|CHN\|854232\|2025"` | None | Affected Key | Internal | `0.1.0` |
| `expected_value` | Expected value or bound | `string` | Text | N/A | Nullable | Validation engine | Format | `"< 5.0% diff"` | None | Expected | Internal | `0.1.0` |
| `actual_value` | Observed value triggering rule | `string` | Text | N/A | Nullable | Validation engine | Format | `"6.4% diff"` | None | Actual | Internal | `0.1.0` |
| `resolution_state` | Quarantine review state | `enum(string)` | `open`, `approved_override`, `rejected`, `resolved_by_source` | N/A | Required | Operator review | State machine | `"open"` | None | State | Internal | `0.1.0` |
| `reviewer` | Approving/reviewing actor | `string` | Handle/role | N/A | `null` while `open` | Operator review | Input | `"maintainer"` | None | Reviewer | Internal | `0.1.0` |
| `reviewed_ts_utc` | Review timestamp | `timestamp` | ISO 8601 UTC | UTC | `null` while `open` | Operator review | Clock | `null` | None | Reviewed At | Internal | `0.1.0` |
| `justification` | Mandatory written reason for resolution | `string` | Free text | N/A | `null` while `open` | Operator review | Input | `null` | None | Justification | Internal | `0.1.0` |

---

## 6. `audit_log` (Append-Only JSONL + DuckDB View)

Stored as append-only JSONL in `data/audit/` and surfaced via a read-only DuckDB view. Records source changes, mapping changes, manual overrides, approvals, rejections, deletions, snapshot promotions, rollbacks, and report publications.

| Field name | Definition | Data type | Allowed values | Unit | Null semantics | Source | Transformation | Example | Validation rule | Display label | Sensitivity | Version |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `event_id` | Unique append-only event ID | `string` | UUID | N/A | Required | Audit logger | Generated | `"evt_8c1..."` | None | Event ID | Internal | `0.1.0` |
| `timestamp_utc` | UTC event timestamp | `timestamp` | ISO 8601 UTC | UTC | Required | Audit logger | System clock | `"2026-12-27T09:00:00Z"` | None | Timestamp | Internal | `0.1.0` |
| `actor` | Who performed the action | `string` | `maintainer`, `cli`, `pipeline` | N/A | Required | Caller context | String | `"maintainer"` | None | Actor | Internal | `0.1.0` |
| `action` | Action performed | `string` | `source_change`, `mapping_change`, `manual_override`, `approval`, `rejection`, `deletion`, `snapshot_promote`, `snapshot_rollback`, `backup`, `report_publish` | N/A | Required | Caller context | Enum | `"snapshot_promote"` | None | Action | Internal | `0.1.0` |
| `target` | Affected resource or snapshot ID | `string` | Path/ID | N/A | Required | Caller context | String | `"snap_20260115_01"` | None | Target | Internal | `0.1.0` |
| `before_hash` | SHA-256 hash prior to change | `string` | 64-char hex or `null` | N/A | `null` for creates | Audit logger | SHA-256 | `"e3b0c4..."` | None | Before Hash | Internal | `0.1.0` |
| `after_hash` | SHA-256 hash after change | `string` | 64-char hex or `null` | N/A | `null` for deletes | Audit logger | SHA-256 | `"9f86d0..."` | None | After Hash | Internal | `0.1.0` |
| `reason` | Why the action occurred | `string` | Free text | N/A | Required | Caller context | Text | `"Monthly refresh passed"` | None | Reason | Internal | `0.1.0` |
| `evidence_ref` | Supporting log/issue/PR link | `string` | URI/path or `null` | N/A | Nullable | Caller context | Text | `"data/audit/refresh_01.json"` | None | Evidence | Internal | `0.1.0` |

---

## 7. `snapshot_manifest` (Reproducibility Seal)

| Field name | Definition | Data type | Allowed values | Unit | Null semantics | Source | Transformation | Example | Validation rule | Display label | Sensitivity | Version |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `snapshot_id` | Unique snapshot identifier | `string` | `snap_YYYYMMDD_HHMMSS` | N/A | Required | Snapshot builder | Generated | `"snap_20260115_061500"` | None | Snapshot ID | Internal | `0.1.0` |
| `created_ts` | Snapshot creation timestamp | `timestamp` | ISO 8601 UTC | UTC | Required | Snapshot builder | Clock | `"2026-01-15T06:15:00Z"` | None | Created At | Internal | `0.1.0` |
| `is_last_good` | Marks fallback snapshot | `boolean` | `true`, `false` | N/A | Required | Snapshot promoter | Toggle | `false` | None | Last Good | Internal | `0.1.0` |
| `software_version` | `memory_intel.__version__` | `string` | Semver | N/A | Required | Package metadata | Read | `"0.1.0"` | None | Software Ver. | Internal | `0.1.0` |
| `schema_version` | Observation schema version | `string` | Semver | N/A | Required | `schemas/` | Read | `"0.1.0"` | None | Schema Ver. | Internal | `0.1.0` |
| `methodology_version` | Docs methodology version | `string` | Semver | N/A | Required | `docs/` | Read | `"0.1.0"` | None | Methodology | Internal | `0.1.0` |
| `calculation_version` | Formula catalog version | `string` | Semver | N/A | Required | `docs/04` | Read | `"0.1.0"` | None | Calc. Ver. | Internal | `0.1.0` |
| `taxonomy_version` | Product taxonomy version | `string` | Semver | N/A | Required | `config/taxonomy/` | Read | `"1.0.0"` | None | Taxonomy Ver. | Internal | `0.1.0` |
| `geo_map_version` | Geography mapping version | `string` | Semver | N/A | Required | `config/geography/` | Read | `"1.0.0"` | None | Geo Map Ver. | Internal | `0.1.0` |
| `source_vintages` | Map of `source_id -> vintage_id` | `object` | JSON map | N/A | Required | Ingestion state | Aggregate | `{"un_comtrade": "v20260115"}` | None | Source Vintages | Internal | `0.1.0` |
| `row_counts` | Row counts per core table | `object` | Map of non-neg ints | Rows | Required | Snapshot builder | Count | `{"native": 12000}` | None | Row Counts | Internal | `0.1.0` |
| `coverage_summary` | Period & reporter coverage metadata | `object` | JSON object | `%` / count | Required | Snapshot builder | Aggregate | `{"latest_complete_m": "2025-11"}` | None | Coverage | Internal | `0.1.0` |
| `stale_sources` | List of stale source IDs | `array<string>` | Source IDs | N/A | Empty array `[]` if fresh | Refresh state | Check `>15d` lag | `[]` | None | Stale Sources | Internal | `0.1.0` |
| `warnings` | Non-fatal build/refresh warnings | `array<string>` | Free text list | N/A | Empty array `[]` if none | Snapshot builder | Collect | `[]` | None | Warnings | Internal | `0.1.0` |
| `file_sha256s` | Map of relative file path → SHA-256 | `object` | 64-char hex values | N/A | Required | Snapshot builder | Hash files | `{"analytics.duckdb": "..."}` | Integrity | File Checksums | Internal | `0.1.0` |
