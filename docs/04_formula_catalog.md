# 04 — Formula Catalog & Financial Conventions

**Version:** `0.1.0`  
**Status:** Locked (Gate 0 baseline)  
**Formula Version Tag:** `0.1.0` (stamped onto `trade_observations_derived.formula_version`)

---

## 1. Financial & Reporting Conventions

| Convention | Locked Rule |
|---|---|
| **Base currency** | **USD** (`USD` canonical reporting currency). Local/native currency values are always preserved in `trade_observations_native.native_value`. |
| **USD precedence** | **Source-provided USD first** (`source_usd_value`). Use derived USD (`native_value * fx_rate_used`) only when source USD is unavailable. |
| **Exchange-rate source** | **ECB** or **BIS** period-average exchange rates (free official public series). |
| **Exchange-rate timing** | Exact **period-average** matching the observation's `period_key` (`YYYY-MM` for monthly, `YYYY` for annual). **Missing FX guard:** If no matching period-average FX rate exists, **never carry forward** a prior period's rate — set `observation_status = incompatible_currency` and leave `canonical_usd_value = null`. |
| **Nominal vs. real values** | **Nominal USD** in V1. No CPI/PPI deflation is applied. |
| **Inflation index & base year** | N/A for V1 (nominal USD). If real series are introduced post-V1, index name and base year will be versioned here. |
| **Sign conventions** | Exports (`X`) and imports (`M`) are stored as **positive values** (`>= 0`). Net trade balance is **`net = X - M`** (positive = trade surplus, negative = trade deficit). |
| **Rounding precision** | Display precision: **USD values = 0 decimals**, **`$M` values = 1 decimal**, **Percentages (`%`) = 1 decimal**, **HHI = integer**. Full numeric precision is preserved internally (`decimal`) prior to final display formatting. |
| **Re-exports** | **Excluded from headline direct exports by default** (Q15). Exposed separately with an explicit opt-in toggle. Reporters that do not separate re-exports are included with a visible `"Includes re-exports / unspecified regime"` badge. |
| **Fiscal-to-calendar conversion** | Official customs trade series are calendar-month/year (`YYYY-MM` / `YYYY`). Any future corporate filings (deferred module) must preserve native fiscal-year labels and never silently align non-calendar fiscal years with calendar periods. |
| **Corporate fiscal-year differences** | Noted as deferred (Company Financials module); when added, display fiscal year-end alongside calendar approximation. |
| **Rolling-period rules** | TTM (trailing 12 months) and YTD sums require **all constituent months to be complete and observed** (`observed_positive` or `observed_true_zero`). Do not compute full-year comparisons from incomplete months. |
| **Rebates, duties & freight** | Customs trade statistics record transaction values per the source's valuation basis (typically FOB for exports, CIF for imports). Rebates/duties/freight adjustments are **never estimated or subtracted** from reported values. |
| **Confidential values** | Suppressed/confidential cells carry `observation_status = confidential` and `null` value. Never substitute zero, carry forward, or impute confidential values. |
| **Unit-value suppression guards** | Suppress implied unit value (`unit_value_valid = false`, `implied_unit_value_usd = null`) whenever: (1) `quantity_1` is missing, (2) `quantity_1 <= 0`, (3) `quantity_1_unit` is unknown/incompatible, or (4) USD value is unavailable. **Never convert between `kg` and `pieces`/`units`.** |
| **FX effect visibility** | Keep local-currency (`native_value`) and USD views inspectable side-by-side wherever data permits. |
| **Overlapping sources** | Rank strictly by **publication recency first**, then authority tier. Keep alternatives side-by-side; badge mixed-source views explicitly. |

---

## 2. Derived Metric Specifications

Every derived metric specifies: **inputs**, **denominator**, **exclusions**, **treatment of zero**, **treatment of missingness**, **rounding**, **units**, and **known limitations**.

### 2.1 Net Trade Balance (`net_trade_usd`)
- **Formula:** `net_trade_usd = X - M`
- **Inputs:** Export value `X` (`canonical_usd_value`, direct exports by default) and Import value `M` (`canonical_usd_value`) for the same reporter, partner, product scope, classification revision, period, and frequency.
- **Denominator:** N/A (difference).
- **Exclusions:** Re-exports excluded from `X` unless opt-in toggle is enabled. `estimated`, `forecast`, `pending_review`, and `rejected_update` rows excluded.
- **Treatment of zero:** `observed_true_zero` is treated as numeric `0`.
- **Treatment of missingness:** If either `X` or `M` is `missing`, `unreported`, `confidential`, `blocked`, `source_error`, or `incompatible_*`, `net_trade_usd = null` (never substitute `0`).
- **Rounding:** Display 0 decimals (USD) or 1 decimal (`$M`).
- **Units:** `USD` (nominal) or `$M` (nominal millions USD).
- **Known limitations:** Export values are typically FOB while import values are typically CIF, creating a structural downward bias in reported net balance relative to pure FOB-FOB.

### 2.2 Year-over-Year Growth (`yoy_pct`)
- **Formula:** `yoy_pct = 100 * (V_t - V_{t-12}) / V_{t-12}` (monthly) or `100 * (V_y - V_{y-1}) / V_{y-1}` (annual)
- **Inputs:** Current period value `V_t` and prior-year same-period value `V_{t-lag}` with identical reporter, partner, product scope, classification revision, flow, and source vintage policy.
- **Denominator:** `V_{t-lag}` (prior-year same-period value).
- **Exclusions:** Suppress across classification breaks (e.g., `2021` vs `2022` HS break unless reconciled), incomplete months, or `estimated`/`forecast`/`pending_review` inputs.
- **Treatment of zero:** If `V_{t-lag} == 0`, suppress (`null`, display `"N/M — base zero"`). If `V_t == 0` and `V_{t-lag} > 0`, result is `-100.0%`.
- **Treatment of missingness:** If either period is missing/unavailable, return `null`.
- **Rounding:** 1 decimal place (`%`).
- **Units:** `%` (percent).
- **Known limitations:** Sensitive to small base values (review trigger VR-15 applies `>= 100% YoY` only on values `>= $1M`). Includes nominal USD FX translation effects for non-USD sources.

### 2.3 Month-over-Month Growth (`mom_pct`)
- **Formula:** `mom_pct = 100 * (V_t - V_{t-1}) / V_{t-1}`
- **Inputs:** Adjacent complete monthly observations (`frequency = M`) with identical dimensions and classification revision.
- **Denominator:** `V_{t-1}` (immediately preceding calendar month).
- **Exclusions:** Annual rows, incomplete months, non-adjacent gaps, `estimated`/`forecast`/`pending_review`.
- **Treatment of zero:** If `V_{t-1} == 0`, suppress (`null`, `"N/M — base zero"`). If `V_t == 0` and `V_{t-1} > 0`, result is `-100.0%`.
- **Treatment of missingness:** If either month is missing/unavailable, return `null`.
- **Rounding:** 1 decimal place (`%`).
- **Units:** `%` (percent).
- **Known limitations:** Not seasonally adjusted; Chinese New Year, quarter-end shipments, and shipping schedules can cause large MoM swings (VR-15 review trigger: `>= 50% MoM` on values `>= $1M`).

### 2.4 Market / Partner Share (`share_pct`)
- **Formula:** `share_pct_i = 100 * V_i / sum_j(V_j)`
- **Inputs:** Entity value `V_i` and mutually exclusive peer/partner set `{V_j}` (never combining aggregates like `EU` with member states).
- **Denominator:** Sum of observed values across the defined, mutually exclusive universe (or explicitly reported `World` total when labeled as `% of reported World`).
- **Exclusions:** Aggregate double-counting prohibited (e.g., never add `EU` to `DEU`, `FRA`, etc.). Exclude `estimated`, `forecast`, `pending_review`.
- **Treatment of zero:** `observed_true_zero` contributes `0` to numerator and denominator; if denominator equals `0`, suppress (`null`).
- **Treatment of missingness:** Missing peers are excluded from the summed observed denominator with a coverage % warning badge.
- **Rounding:** 1 decimal place (`%`).
- **Units:** `%` (percent).
- **Known limitations:** Shares across incomplete reporter/partner sets may sum to `< 100%` of true global trade; always display coverage %.

### 2.5 Herfindahl-Hirschman Index (`hhi`)
- **Formula:** `HHI = sum_i (s_i ^ 2)`, where `s_i = 100 * V_i / sum_j(V_j)` is the percentage share of entity `i` (scale `0` to `10,000`).
- **Inputs:** Mutually exclusive partner or reporter shares `s_i` for a single period, flow, and product scope.
- **Denominator:** Embedded in `s_i` (`sum_j(V_j)`).
- **Exclusions:** Exclude `World` and aggregate groups (`EU` alongside members). Exclude `estimated`, `forecast`, `pending_review`. Flag `Areas, nes` / `Confidential` if included or excluded.
- **Treatment of zero:** `observed_true_zero` shares contribute `0` to HHI. If total denominator is `0`, suppress (`null`).
- **Treatment of missingness:** Missing entities are not imputed; display entity coverage count alongside HHI.
- **Rounding:** Integer (`0` decimals).
- **Units:** Index points (`0–10,000`).
- **Known limitations:** Underestimates concentration when trade flows route through entrepôt hubs (HK, SG) or masks true supplier concentration (memory IC fabrication is far more concentrated by firm than by customs territory).

### 2.6 Implied Unit Value (`implied_unit_value_usd`)
- **Formula:** `implied_unit_value_usd = canonical_usd_value / quantity_1`
- **Inputs:** `canonical_usd_value` (`USD`) and `quantity_1` in its native `quantity_1_unit`.
- **Denominator:** `quantity_1`.
- **Exclusions:** **Strictly suppressed** (`unit_value_valid = false`, value `null`) if `quantity_1` is missing, `quantity_1 <= 0`, `quantity_1_unit` is unknown/missing, or USD value is unavailable. Never aggregate across differing units and never convert `kg <-> pieces`.
- **Treatment of zero:** If `quantity_1 == 0`, suppress (`qty_non_positive`). If `canonical_usd_value == 0` and `quantity_1 > 0` (`observed_true_zero`), result is `0.00`.
- **Treatment of missingness:** Any missing value or quantity sets `implied_unit_value_usd = null`.
- **Rounding:** Display 2 decimals (`USD/unit`) or appropriate precision for small units; full precision stored internally.
- **Units:** `USD / <quantity_1_unit>` (always display the unit explicitly, e.g., `USD/kg`).
- **Known limitations:** Heavily affected by product mix inside broad `HS 854232` (DRAM vs NAND vs high-value HBM packaging weight). It is **not** a contract DRAM/NAND ASP.

### 2.7 Symmetric Percentage Difference (`sym_pct_diff`)
- **Formula:** `sym_pct_diff = 200 * (A - B) / (|A| + |B|)`
- **Inputs:** Comparable pair values `A` (reporter/exporter or source 1) and `B` (partner/importer or source 2).
- **Denominator:** `|A| + |B|`.
- **Exclusions:** Applied only when comparability rules pass (e.g., strict 8-key match for mirror pairs).
- **Treatment of zero:** If `A == 0` and `B == 0`, suppress (`null`, no meaningful relative difference). If one is `0` and the other is positive, `sym_pct_diff` equals `+200.0%` or `-200.0%`.
- **Treatment of missingness:** If either `A` or `B` is missing/unavailable, return `null`.
- **Rounding:** 1 decimal place (`%`).
- **Units:** `%` (symmetric percent, bounded `[-200%, +200%]`).
- **Known limitations:** Symmetric bounds avoid infinite percentages when one side is near zero, but require reading alongside `abs_diff_usd` for materiality.

### 2.8 Unadjusted FOB-vs-CIF Mirror Gap (`mirror_gap`)
- **Formula:** `abs_diff_usd = reporter_value_usd - partner_value_usd`; `sym_pct_diff = 200 * (reporter_value_usd - partner_value_usd) / (|reporter_value_usd| + |partner_value_usd|)`
- **Inputs:** Strictly matched 8-key pair from `mirror_comparisons` (`reporter_basis`, `partner_basis` preserved).
- **Denominator:** `|reporter_value_usd| + |partner_value_usd|`.
- **Exclusions:** **Do not silently subtract freight/insurance**, do not average the two sides, and do not label unmatched rows as mirror pairs. Optional informational freight/insurance reference band notes may be displayed alongside, never applied to the numbers.
- **Treatment of zero:** Both zero → `sym_pct_diff = null`, `abs_diff_usd = 0`. One zero → `±200.0%`.
- **Treatment of missingness:** Missing side → no valid mirror pair (`unmatched`).
- **Rounding:** `abs_diff_usd` 0 decimals (USD) / 1 decimal (`$M`); `sym_pct_diff` 1 decimal (`%`).
- **Units:** `USD` and `%`.
- **Known limitations:** Importer CIF systematically exceeds exporter FOB due to insurance/freight. Re-export hubs (HK/SG), time-in-transit lags between monthly exports and arrivals, partner attribution rules (country of origin vs. consignment), and confidentiality also drive legitimate gaps. Trigger (`|sym_pct_diff| >= 10%`) flags items for review, not proof of error.
