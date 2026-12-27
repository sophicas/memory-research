# 08 — Research Methodology

> **Status:** V1 Active Baseline (`methodology_version: 1.0.0`)  
> **Usage Scope:** Personal, non-commercial research only (each upstream source's own terms remain independently controlling).  
> **Related Specs:** `docs/01_requirements_decisions.md`, `docs/03_data_dictionary.md`, `docs/04_formula_catalog.md`, `docs/05_validation_spec.md`

---

## 1. Purpose & Evidence Discipline

The Global Memory Industry Intelligence System produces **auditable, versioned, reproducible** trade intelligence for semiconductor memory products. Every figure surfaced in the dashboard or exported briefing is strictly tagged with its evidence provenance label:

| Evidence Label | Meaning | Usage Rule |
|---|---|---|
| **`OBSERVED`** | Direct record parsed from an official or approved source response (or test fixture in dev). | Eligible for headline totals only when `quality_status` is `observed_positive` or `observed_true_zero`. |
| **`CALCULATED`** | Deterministic result derived from `OBSERVED` inputs via versioned formulas (e.g., USD totals, HHI, symmetric % diff, unit values). | Stored in `trade_observations_derived` or computed at read time; never overwrites native fields. |
| **`ESTIMATED`** | Qualified reference range, informational band, or contextual approximation (e.g., freight/insurance reference band in mirror diagnostics). | Never subtracted from or silently blended into `OBSERVED` trade values. |
| **`INTERPRETATION`** | Analytical commentary, synthesis, or strictly isolated qualitative industry commentary (`qualitative_lead`). | Visually and structurally segregated from quantitative trade tables and totals. |
| **`SYNTHETIC`** | Offline test/demo fixture data used for development and verification prior to Gate 1 live pulls. | Must carry an unmistakable ribbon/banner and `is_synthetic: true` in all UI views, HTML briefings, CSV headers, and JSON envelopes. **Never** presented as real trade evidence. |

---

## 2. Product Taxonomy & HS 2022 Classification Breaks

- **Comparable baseline:** Harmonized System 2022 (`HS 2022`). Pre-2022 historical series (targeting `2017+` per Q11) are flagged as **pre-break series** and never silently concatenated across classification revisions.
- **Core code (`HS 854232`):** Electronic integrated circuits — memories. At the 6-digit international level, `HS 854232` **combines DRAM, NAND/Flash, and other memory ICs**. HBM is rarely separated even in national 8/10-digit schedules.
- **National extensions:** Where national schedules (e.g., Korea `HSK`, US `HTS10`/`ScheduleB`, China `GACC`, Taiwan `CCC`, Japan `JP_STAT`, EU `CN8`) split DRAM vs. NAND/Flash, native codes are preserved verbatim alongside harmonised mappings without silent blending.
- **Separate proxy code (`HS 852351`):** Solid-state non-volatile storage devices (SSDs) are tracked **strictly separately** from `HS 854232` memory ICs.
- **Source reference:** `config/taxonomy/product_taxonomy_v1.yaml` and `config/taxonomy/concordance_hs2022_national.csv`.

---

## 3. Geography, Entities & Non-Mappable Aggregates

- **Distinct reporting economies:** Hong Kong (`HKG`), Macau (`MAC`), Taiwan (`TWN`), and Singapore (`SGP`) are tracked as **strictly distinct entities**.
- **EU aggregate vs. member states:** `EU_AGG` is never summed together with individual EU member states in shares or HHI calculations.
- **Non-mappable aggregates:** `World` (`WLD`), `Areas, nes` (`AREAS_NES`), and `Confidential` (`CONFIDENTIAL`) are isolated into a dedicated side rail below the map and excluded from bilateral corridor rankings and HHI sums.
- **Map joins:** Natural Earth `1:50m` (`assets/geo/ne_50m_admin_0_countries.geojson`) joins strictly on `ADM0_A3` / `ISO_A3` (never `ISO_A2`, since Taiwan is coded `CN-TW` in Natural Earth).

---

## 4. Currency, FX Conversion & Unit-Value Guards

- **Base currency (Q12–Q13):** Nominal USD.
  - **Source-provided USD** always takes precedence (`source_usd_value`).
  - Where only native currency is available, **period-average FX** from ECB or BIS is applied (`native_value * usd_per_native`), preserving native value, currency, FX rate, FX source, and FX period.
  - **Missing FX rule:** If no FX rate exists for the exact `(currency, period)`, the system **never carries forward** a prior rate. The observation is marked `incompatible_currency` and USD value remains `null`.
- **Implied Unit Values:**
  - Formula: `canonical_usd_value / quantity_1`.
  - **Strict guards:** Suppressed (`null`, `unit_value_valid = false`) whenever `quantity_1 <= 0`, `quantity_1` is missing, or units differ across records being compared.
  - **No cross-unit conversion:** The system never converts between `kg` and `pieces`/`units`.
  - **Interpretation guardrail:** Implied customs unit values reflect broad product-mix averages and are **not** contract ASPs.

---

## 5. Direct Flows, Re-exports & Unspecified Regimes

- **Q15 default:** Explicitly reported **`re_export`** and **`re_import`** flows are **excluded** from headline direct export/import totals, net trade balance, and default CSV/JSON exports.
- **Opt-in visibility:** Analysts may inspect re-exports via the `include_reexports=true` filter in `/trade`, `/api/trade`, `/api/exports/csv`, `/api/exports/json`, and CLI export commands.
- **Unspecified / combined regimes:** Reporters whose customs regime mixes direct and re-export trade carry explicit badges (`"Includes re-exports / unspecified regime"`) and are counted in Section 07 of the Executive Briefing.

---

## 6. Mirror Comparisons (FOB vs. CIF)

- **Strict 8-key join:** Reporter exports and partner imports are paired only when all 8 keys match: `period_key`, `frequency`, `product_equivalence_key`, `classification_revision`, `direction_reversed`, `flow_compatible`, `quantity_basis_compatible`, and `unit_compatible`.
- **Basis separation:** Exporter **FOB** and importer **CIF** declarations are kept strictly separate.
- **Symmetric percentage difference:**
  ```text
  sym_pct_diff = 200 * (A - B) / (|A| + |B|)
  ```
  - Mirror review trigger: `|sym_pct_diff| >= 10.0%` (configurable in `config/app.yaml`).
  - **No silent reconciliation:** Freight/insurance reference bands are informational notes (`ESTIMATED`) only and are never subtracted from observed trade values.

---

## 7. 17-State Observation Status & Non-Numeric Accounting

All 17 `observation_status` values remain distinct across storage, validation, API, UI, and exports:
- **Numeric observed:** `observed_positive`, `observed_true_zero`.
- **Non-numeric (never coerced to 0):** `missing`, `unreported`, `confidential`, `blocked`, `source_error`.
- **Compatibility flags:** `incompatible_classification`, `incompatible_period`, `incompatible_product`, `incompatible_currency`, `incompatible_unit`.
- **Lifecycle / governance:** `estimated`, `forecast`, `stale`, `pending_review`, `rejected_update`.

---

## 8. Source Tie-Breaking & Qualitative Isolation

- **Overlapping quantitative sources:** Ranked strictly by **publication recency first** (newest vintage wins), then authority tier. Alternative sources remain preserved side-by-side and inspectable.
- **Qualitative tier isolation:** Industry commentary (RSS feeds, institutional notes, and gated X API v2 adapter `qual_x_api_v2`) lives in a separate `qualitative_items` table and is never blended into quantitative trade totals.
- **Unverified discovery leads:** Leads such as Moneyrecipe are logged strictly as `UNVERIFIED_LEAD` in `docs/07_rejected_sources_log.md` and excluded from production ingestion.

---

## 9. Concentration & Change Metrics

- **Herfindahl-Hirschman Index (HHI):** `sum((share_i * 100)^2)` over positive non-aggregate entities (0–10,000 scale).
  - `< 1,500`: Unconcentrated
  - `1,500–2,500`: Moderately concentrated
  - `> 2,500`: Highly concentrated
- **Annual-vs-months reconciliation trigger:** `>= 5.0%` symmetric % difference (evaluated only when all 12 monthly periods are complete).
- **Extreme change anomaly triggers:** `>= 50%` MoM or `>= 100%` YoY on values `>= $1M` USD.

---

## 10. Formatting Conventions (Q13)

- **Nominal USD tables:** 0 decimals (e.g., `$12,450,000`, `-$2,000,000`).
- **KPI cards (`$M`):** 1 decimal (e.g., `$12.5M`, `-$2.0M` — minus sign always before `$`).
- **Percentages:** 1 decimal (e.g., `+12.4%`, `-10.2%`).
- **HHI:** integer (e.g., `2,840`).
