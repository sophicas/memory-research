# Validation Specification & Quarantine Workflow

**Version:** `0.1.0`  
**Status:** Locked (Gate 0 baseline)  
**Trigger Config Target:** `config/app.yaml` (Phase 1)

Validation rules protect analytical integrity by catching schema defects, semantic mismatches, revisions, and material anomalies before any snapshot promotion. Review triggers are **signals for maintainer inspection**, not automated proofs of source error.

---

## 1. Calibrated Review Triggers (Initial Locked Defaults)

| Trigger | Initial Threshold | Status / Action |
|---|---|---|
| **Annual vs. complete-month reconciliation** (`VR-17`) | `>= 5%` discrepancy (`\|sym_pct_diff\| >= 5.0%` or `>= 5.0%` vs annual) | Flag `quarantine` / `pending_review` (requires all 12 months complete; never reconcile partial years). |
| **Mirror discrepancy** (`VR-18`) | `>= 10%` symmetric % difference (`\|sym_pct_diff\| >= 10.0%`) | Flag `warning` + `exceeds_trigger = true` on valid 8-key mirror pairs. |
| **Extreme MoM change** (`VR-15`) | `>= 50%` MoM on values `>= $1M` (`1,000,000 USD`) | Flag `quarantine` / `pending_review` for inspection. |
| **Extreme YoY change** (`VR-15`) | `>= 100%` YoY on values `>= $1M` (`1,000,000 USD`) | Flag `quarantine` / `pending_review` for inspection. |
| **Stale series detection** | `> 15 days` past expected source release lag | Mark `observation_status = stale` (retain `last_good` values with prominent stale badge). |

*Note:* Final thresholds remain configurable in `config/app.yaml` and subject to maintainer calibration after initial real-data ingestion post-Gate 1.

---

## 2. All 21 Validation Rules (`VR-01`–`VR-21`)

| Rule ID | Rule Name | Definition / Check | Severity | Automated Action |
|---|---|---|---|---|
| **VR-01** | **Required identifiers** | Verify all required keys/metadata (`reporter_code_native`, `partner_code_native`, `flow_code`, `period_key`, `frequency`, `product_code_native`, `classification_system`, `classification_revision`, `source_publisher`, `dataset_name`, `source_url`, `retrieval_ts_utc`, `vintage_id`, `licence_status`, `quality_status`) are present and non-empty. | `error` | Reject row into `quarantine_queue`; block snapshot promotion if batch-wide. |
| **VR-02** | **Period format** | Validate `period_key` matches `YYYY-MM` (month `01`–`12`) for `M` or `YYYY` for `A`; reject invalid/future dates for historical series. | `error` | Reject row; tag `incompatible_period`. |
| **VR-03** | **Frequency** | Validate `frequency` is an allowed code (`M`, `A`, reserved `Q`) and matches `period_key` format and dataset declaration. | `error` | Reject row; tag `incompatible_period`. |
| **VR-04** | **Duplicate keys** | Detect duplicate natural keys `(source_id, vintage_id, reporter_code_native, partner_code_native, flow_code, period_key, frequency, product_code_native, customs_regime, re_export_indicator, incoterm_basis)`. | `error` | Quarantine duplicate set; never silently sum or drop duplicates. |
| **VR-05** | **Reporter code** | Confirm `reporter_code_native` is known in `config/geography/` or mapped cleanly; preserve leading zeros. | `warning` / `quarantine` | Flag unmapped codes for review; never guess ISO mappings. |
| **VR-06** | **Partner code** | Confirm `partner_code_native` resolves to a known entity (including `World`, `Areas, nes`, `Confidential`, `HK`, `MO`, `TW`, `SG`, `EU`). | `warning` / `quarantine` | Flag unmapped partner codes; isolate non-mappable codes in side rail. |
| **VR-07** | **Product code** | Confirm `product_code_native` matches expected code format and exists in `config/taxonomy/` (or is flagged unmapped). Keep `852351` separate from `854232`. | `quarantine` | Flag unknown codes; prevent mixing SSD `852351` into `854232`. |
| **VR-08** | **Classification version** | Verify `classification_system` and `classification_revision` (e.g., `HS2022`) are declared and compatible with the series period (`2022+` vs pre-break `2017–2021`). | `warning` / `quarantine` | Tag `incompatible_classification` if mixed across break; suppress invalid rankings. |
| **VR-09** | **Flow** | Validate `flow_code` (`export`, `import`, `re_export`, `re_import`, `unspecified`) and ensure re-exports stay distinguishable from direct exports. | `error` | Reject invalid flow labels; badge `unspecified` regimes. |
| **VR-10** | **Currency** | Validate `native_currency` is a valid ISO 4217 code whenever `native_value` is present; require exact period-average ECB/BIS FX if `source_usd_value` is missing. | `error` / `warning` | If FX missing, **never carry forward** — mark `incompatible_currency` and leave USD `null`. |
| **VR-11** | **Quantity unit** | Validate `quantity_1_unit` / `quantity_2_unit` against canonical unit list. Check for unit changes across periods and block `kg <-> pieces` conversion. | `warning` | Suppress `implied_unit_value_usd` (`incompatible_unit`) on missing/zero/non-positive/mismatched unit. |
| **VR-12** | **Valuation** | Verify `valuation_basis` and `incoterm_basis` (`FOB`, `CIF`, `FAS`, `mixed`, `unknown`) are explicitly recorded. | `warning` | Preserve `FOB` vs `CIF` separately; warn if `unknown` or `mixed`. |
| **VR-13** | **Missingness** | Distinguish `missing`, `unreported`, `confidential`, `blocked`, and `source_error`. Never coerce nulls to `0`. | `info` / `warning` | Enforce exact `observation_status` enum; exclude from valid numeric totals. |
| **VR-14** | **Zero values** | Confirm reported zeros are explicit numeric `0` (`observed_true_zero`), not artifacts of null-coercion, blank strings, or sentinel codes. | `info` / `warning` | Keep true zero distinct and visible; verify against prior periods if sudden drop to zero occurs on `>= $1M` series. |
| **VR-15** | **Extreme changes** | Detect MoM `>= 50%` or YoY `>= 100%` on observations where `max(current, prior) >= $1,000,000`. | `quarantine` | Place in `quarantine_queue` with `pending_review`; do not silently delete. |
| **VR-16** | **Revisions** | Compare incoming vintage against prior vintage on matching natural keys; record material deltas, status transitions, and withdrawals. | `info` / `warning` | Preserve prior vintage history where licence permits; tag `revision_status = revised`. |
| **VR-17** | **Annual-month reconciliation** | For reporters/periods with **all 12 complete months**, compare `sum(M01..M12)` against reported annual (`A`) total. Trigger at **`>= 5%`** discrepancy. | `quarantine` | Skip if any month is incomplete/missing; flag `pending_review` if `>= 5%`. |
| **VR-18** | **Reporter-partner discrepancies** | Run strict 8-key mirror comparison (`docs/methodology/formulas.md` §2.8). Trigger at **`>= 10%`** symmetric % difference (`sym_pct_diff`). | `warning` | Record `exceeds_trigger = true` and retain unadjusted FOB-vs-CIF gap. |
| **VR-19** | **Cross-source totals** | Compare overlapping sources for the same reporter/partner/product/period; log material divergence while ranking strictly recency-first then authority tier. | `warning` | Keep alternative sources side-by-side; badge mixed-source views. |
| **VR-20** | **Country-code changes** | Detect changes in native reporter/partner codes or names between vintages or relative to `config/geography/boundary_map.yaml`. | `quarantine` | Block silent remapping; require maintainer approval and version bump in `geo_map_version`. |
| **VR-21** | **Product-code changes** | Detect added, retired, split, or merged product codes relative to `config/taxonomy/product_taxonomy_v1.yaml` and concordances. | `quarantine` | Block silent remapping; flag `incompatible_product` / `incompatible_classification` until reviewed. |

---

## 3. Quarantine & Review Workflow

1. **Detection:** When a row triggers a `quarantine` or `error` rule, the validation engine writes an entry to `validation_issues` and routes the row into `quarantine_queue` with `observation_status = pending_review` and `resolution_state = open`.
2. **Isolation:** Quarantined rows **never** enter promoted headline totals, rankings, HHI, or briefing exports. The last valid snapshot (`last_good`) continues serving unaffected observations.
3. **Maintainer Inspection (`/operator` or CLI):** The maintainer inspects `rule_id`, `expected_value`, `actual_value`, source link, prior vintage, and raw artifact excerpt.
4. **Resolution Actions (all logged to append-only `audit_log` with mandatory written `justification`):**
   - `approved_override` — Accept row into next snapshot with explicit caveat note (override must be reversible).
   - `rejected` — Mark `observation_status = rejected_update`; retain audit trace where licence permits.
   - `resolved_by_source` — Source publishes corrected vintage; close issue referencing the new `vintage_id`.
5. **No Silent Fixes:** Neither the pipeline nor UI may silently fill missing periods, average mirror pairs, carry FX forward, or coerce nulls to zero.
