export interface CoverageSummary {
  scope_note?: string;
  wave?: string;
  periods?: string[];
  latest_period?: string;
  reporter_count?: number;
  observation_count?: number;
  fx_rate_count?: number;
  mirror_pair_count?: number;
  sources_allowlisted?: string[];
  sources_succeeded?: string[];
  sources_failed?: string[];
}

export interface ValidationSummary {
  total_issues?: number;
  quarantined_count?: number;
  rejected_normalization_count?: number;
  severity_counts?: Record<string, number>;
}

export interface SnapshotMeta {
  snapshot_id: string | null;
  data_label: string;
  is_synthetic: boolean;
  created_ts: string | null;
  banner_text: string;
  stale_sources: string[];
  warnings: string[];
  source_vintages?: Record<string, string>;
  coverage_summary?: CoverageSummary;
  validation_summary?: ValidationSummary;
  software_version?: string;
  schema_version?: string;
  methodology_version?: string;
  calculation_version?: string;
}

export interface HealthResponse {
  status: string;
  snapshot_id: string | null;
  data_label: string;
  is_synthetic: boolean;
  created_ts: string | null;
  banner_text?: string;
  stale_sources?: string[];
  warnings?: string[];
  source_vintages?: Record<string, string>;
  coverage_summary?: CoverageSummary;
  gate_1_approved: boolean;
  live_ingestion_enabled: boolean;
  server_bind: string;
  configured_server_bind?: string;
  runtime_server_bind?: string | null;
  frontend_built: boolean;
}

export interface LeadingRoute {
  origin: string;
  destination: string;
  value_usd: number;
  period_count: number;
  first_month: string;
  last_month: string;
  exporter_usd: number;
  mirror_usd: number;
  top_outgoing: boolean;
  top_incoming: boolean;
  export_share: number;
  import_share: number;
}

export type PartnerRoute = [origin:string, destination:string, usd:number, months:number,
  first:string, last:string, exporter:number, mirror:number, outgoing:number, incoming:number];

export interface OverviewResponse {
  partner_routes?: PartnerRoute[];
  comparable_trend?: {
    reporter_count: number;
    incomplete_reporters: string[];
    coverage_changes?: Record<string, {lost: string[]; added: string[]}>;
    monthly: OverviewResponse["monthly_trend"];
  } | null;
  leading_routes?: LeadingRoute[];
  counting?: "routes" | "declarations";
  local_preview?: string | null;
  preview_months?: Record<string,number>;
  available_periods?: string[];
  selected_period?: string;
  provisional_jp_imports?: string[];
  cn8_vintage?: string | null;
  mass_values?: Array<{hs6:string; flow:string; period:string; usd_per_kg:number; coarse_comext?:boolean}>;
  all_corridors?: OverviewResponse["top_corridors"];
  snapshot_meta: SnapshotMeta;
  kpis: {
    total_trade_usd: number;
    gross_total_label?: string;
    export_usd: number;
    import_usd: number;
    net_balance_usd: number | null;
    net_balance_reason?: string | null;
    active_reporters: number;
    period_count: number;
    latest_period: string | null;
    observation_count: number;
    observed_status_count?: number;
    observed_status_pct?: number | null;
    usd_coverage_count?: number;
    usd_coverage_pct?: number | null;
    hhi: number | null;
    hhi_population?: string;
    hhi_entity_count?: number;
    hhi_classification: string;
    top3_share_pct: number | null;
    mirror_pairs_count: number;
    mirror_valid_count?: number;
    mirror_incompatible_count?: number;
    mirror_unmatched_count?: number;
    mirror_eligible_trigger_count?: number;
    mirror_triggers_count: number;
    mirror_trigger_threshold_pct?: number;
    validation_issues_count: number;
    quarantine_count: number;
    stale_sources_count: number;
  };
  monthly_trend: Array<{
    period_key: string;
    export_usd: number;
    import_usd: number;
    total_usd: number;
  }>;
  top_reporters: Array<{ name: string; value_usd: number }>;
  top_partners: Array<{ name: string; value_usd: number }>;
  top_corridors: Array<{
    reporter: string;
    partner: string;
    flow_code: string;
    value_usd: number;
    obs_count: number;
    periods?: string[];
    period_count?: number;
  }>;
  country_map_values: Array<{
    adm0_a3: string;
    name: string;
    entity_id: string;
    export_usd: number;
    import_usd: number;
    total_usd: number;
    obs_count: number;
  }>;
  partner_map_values?: Array<{
    adm0_a3: string;
    name: string;
    entity_id: string;
    export_usd: number;
    import_usd: number;
    total_usd: number;
    obs_count: number;
  }>;
  product_breakdown?: Array<{
    hs6: string;
    label: string;
    export_usd: number;
    import_usd: number;
    total_usd: number;
    obs_count: number;
    share_pct: number;
  }>;
  cn8_checks?: Partial<Record<"imports" | "exports", {
    months: number; parent: number; detail: number; shortfall: number; excess: number;
  }>>;
  cn8_breakdown?: Array<{
    capacity?: Array<{code: string; above_512_mbit: boolean; imports: number; exports: number}>;
    imports: number; exports: number;
    cn8: string;
    start: string;
    end: string;
    label: string;
    total_usd: number;
    share_pct: number;
  }>;
  map_join_spec: {
    primary_key: string;
    fallback_key: string;
    forbidden_key: string;
  };
  non_mappable_rail: Array<{
    entity_name: string;
    entity_code: string;
    reporter: string;
    flow_code: string;
    period_key: string;
    value_usd: number | null;
    status: string;
    reason: string;
  }>;
  status_counts: Record<string, number>;
  alerts: Array<{
    rule_id: string;
    severity: string;
    message: string;
    source_id: string;
  }>;
  deferred_modules: Array<{
    id: string;
    name: string;
    target_phase: string;
    scope: string;
    missing_data_rationale: string;
  }>;
}

export interface TradeObservation {
  observation_id: string;
  source_id: string;
  dataset_id?: string;
  reporter_name_native: string;
  reporter_code_native: string;
  partner_name_native: string;
  partner_code_native: string;
  flow_code: string;
  period_key: string;
  frequency: string;
  product_code_native: string;
  product_desc_native?: string;
  classification_system?: string;
  classification_revision?: string;
  customs_regime?: string;
  native_value: number | null;
  native_currency: string | null;
  source_usd_value: number | null;
  canonical_usd_value: number | null;
  usd_value_source?: string | null;
  fx_rate_used?: number | null;
  fx_source?: string | null;
  quantity_1: number | null;
  quantity_1_unit: string | null;
  implied_unit_value_usd: number | null;
  unit_value_valid: boolean | null;
  unit_value_suppress_reason: string | null;
  valuation_basis: string | null;
  incoterm_basis: string | null;
  re_export_indicator?: string | null;
  quality_status: string;
  revision_status?: string;
  licence_status?: string;
  source_url?: string;
  retrieval_ts_utc?: string;
  publication_date?: string;
  vintage_id?: string;
  notes_caveats?: string;
  validation_flags?: string[];
  reporter_entity_id?: string;
  partner_entity_id?: string;
  harmonised_product_id?: string;
  is_synthetic: boolean;
  data_label: string;
}

export interface TradeResponse {
  counting?: "routes" | "declarations";
  local_preview?: string | null;
  preview_months?: Record<string,number>;
  snapshot_meta: SnapshotMeta;
  rows: TradeObservation[];
  total_count: number;
  page: number;
  page_size: number;
  sort_by: string;
  sort_dir: "asc" | "desc";
  active_filters: Record<string, string>;
  facets: {
    reporters: string[];
    partners: string[];
    flows: string[];
    hs_codes: string[];
    product_groups: string[];
    source_ids: string[];
    valuation_bases: string[];
    statuses: string[];
    periods: string[];
    frequencies?: string[];
    classification_revisions?: string[];
    customs_regimes?: string[];
    country_groups?: string[];
  };
  aggregations: {
    rankings: Array<{ entity: string; value_usd: number }>;
    partner_rankings: Array<{ entity: string; value_usd: number }>;
    small_multiples: Array<{
      entity: string;
      series: Array<{ period_key: string; value_usd: number | null; status?: string; reason?: string | null }>;
    }>;
    corridor_matrix: {
      reporters: string[];
      partners: string[];
      cells: Array<{ reporter: string; partner: string; value_usd: number }>;
    };
    composition: Array<{ product_group: string; value_usd: number }>;
    hhi: {
      hhi: number | null;
      top3_share_pct: number | null;
      classification: string;
      entity_count: number;
      total_usd: number;
    };
  };
}

export interface MirrorPair {
  period_key: string;
  frequency: string;
  product_equivalence_key: string;
  classification_revision: string;
  direction_reversed: boolean;
  flow_compatible: boolean;
  quantity_basis_compatible: boolean;
  unit_compatible: boolean;
  reporter_entity_id: string;
  partner_entity_id: string;
  reporter_obs_id: string;
  partner_obs_id: string;
  reporter_value_usd: number | null;
  partner_value_usd: number | null;
  reporter_basis: string | null;
  partner_basis: string | null;
  abs_diff_usd: number | null;
  sym_pct_diff: number | null;
  historical_deviation: number | null;
  exceeds_trigger: boolean;
  compatibility_status: string;
  freight_insurance_note: string | null;
  caveats: string | null;
}

export interface MirrorResponse {
  counts: { valid_pair_count: number; incompatible_count: number; unmatched_count: number; eligible_trigger_count: number };
  snapshot_meta: SnapshotMeta;
  pairs: MirrorPair[];
  total_count: number;
  all_pairs_count: number;
  flagged_count: number;
  trigger_threshold_pct: number;
  reconciliation_policy: string;
  freight_insurance_note: string;
}

export interface SourceRecord {
  source_id: string;
  module: string;
  authority_tier: number | null;
  status: string;
  source_tier: string;
  access_channel?: string;
  tag?: string;
  publisher: string;
  dataset: string;
  url?: string;
  access_method?: string;
  reporter_coverage?: string;
  partner_coverage?: string;
  product_coverage?: string;
  classification?: string;
  frequency?: string;
  historical_depth?: string;
  publication_lag?: string;
  units?: string;
  valuation?: string;
  terms?: string;
  commercial_use_rights?: string;
  automated_access_rights?: string;
  local_retention_rights?: string;
  redistribution_rights?: string;
  api_key_requirements?: string;
  authentication_requirements?: string;
  rate_limits?: string;
  limitations?: string;
  last_review_date?: string;
  retirement_status?: string;
  schema_version?: string;
  expected_lag_days?: number;
  revision_policy?: string;
  attribution_requirements?: string;
  contact?: string;
  strict_ui_isolation: boolean;
  never_mix_with_numeric_totals: boolean;
  handles: string[];
  rights_decision: string;
  rights_note: string;
  unresolved_questions?: string[];
  rights_item_counts: Record<string, number>;
  rights_items_total: number;
  rights_items?: Record<string, { status?: string; note?: string }>;
  rights_reviewer?: string | null;
  rights_review_date?: string | null;
  rights_approval_date?: string | null;
  config_path: string;
  is_stale?: boolean;
  last_vintage?: string | null;
  row_count?: number;
}

export interface EvidenceResponse {
  snapshot_meta: SnapshotMeta;
  qualitative_sources: SourceRecord[];
  catalog_sources: SourceRecord[];
  leads: Array<{
    lead_id: string;
    name: string;
    status: string;
    excluded_from_production: boolean;
    source_tier: string;
    data_label: string;
    reference_doc: string;
    summary: string;
    reason: string;
  }>;
  qualitative_items: Array<Record<string, unknown>>;
  isolation_policy: string;
}

export interface MethodologyResponse {
  snapshot_meta: SnapshotMeta;
  formulas: Array<{
    id: string;
    name: string;
    expression: string;
    guard: string;
    status_when_invalid: string;
  }>;
  validation_rules: Array<{
    rule_id: string;
    name: string;
    definition: string;
    severity: string;
    automated_action: string;
  }>;
  validation_thresholds: Record<string, unknown>;
  glossary: {
    version: string;
    status: string;
    approved_by: string | null;
    note: string;
    total_terms: number;
    status_counts: Record<string, number>;
    domain_counts: Record<string, number>;
    terms: Array<{
      key: string;
      domain: string;
      en: string;
      zh_cn: string;
      definition_en: string;
      status: string;
    }>;
  };
  product_taxonomy?: {
    taxonomy_version?: string;
    baseline?: string;
    description?: string;
    nodes?: Array<{
      product_id?: string;
      id?: string;
      name_en?: string;
      label?: string;
      hs_codes?: string[];
      hs6?: string;
      parent_id?: string | null;
      level?: string;
      notes?: string;
      separate_from_memory_ic?: boolean;
      [key: string]: unknown;
    }>;
    groups?: Array<Record<string, unknown>>;
    [key: string]: unknown;
  };
  geography: {
    geo_map_version: string;
    map_join_config: {
      dataset_file?: string;
      primary_geojson_property?: string;
      fallback_geojson_property?: string;
      forbidden_join_properties?: string[];
      notes?: string;
    };
    entities?: Array<{
      entity_id: string;
      name_en: string;
      iso3?: string | null;
      iso2?: string | null;
      category?: string;
      mappable?: boolean;
      notes?: string;
    }>;
    groups?: Array<{
      group_id: string;
      name_en: string;
      aggregate_entity_id?: string | null;
      allow_add_aggregate_to_members?: boolean;
      notes?: string;
      members?: Array<{
        entity_id: string;
        valid_from?: string | null;
        valid_to?: string | null;
        note?: string;
      }>;
    }>;
  };
  deferred_modules?: {
    deferred_modules: Array<{
      id: string;
      name: string;
      target_phase: string;
      scope: string;
      missing_data_rationale: string;
    }>;
    v1_1_ux_deferrals?: Array<Record<string, unknown>>;
  };
  rights_summary: {
    total_sources: number;
    by_decision: Record<string, number>;
    blocked_count: number;
  };
  data_dictionary_summary: {
    native_fields_count: number;
    observation_status_states: number;
    mirror_join_keys: number;
    validation_rules_count: number;
    reference_doc: string;
  };
}

export interface BriefingResponse {
  snapshot_meta: SnapshotMeta;
  title: string;
  section_count: number;
  sections: Array<{
    number: number;
    id: string;
    title: string;
    label: string;
    content: string;
    chart_ref?: string;
    highlights: string[];
  }>;
  charts: {
    monthly_trend: Array<{
      period_key: string;
      export_usd: number;
      import_usd: number;
      total_usd: number;
    }>;
    top_reporters: Array<{ name: string; value_usd: number }>;
    top_corridors: Array<{
      reporter: string;
      partner: string;
      flow_code: string;
      value_usd: number;
    }>;
    mirror_gaps: Array<{
      pair: string;
      period_key: string;
      sym_pct_diff: number | null;
      exceeds_trigger: boolean;
    }>;
  };
}

export interface RefreshJob {
  job_id: string;
  status: string;
  current_step_index: number;
  current_step_name: string;
  progress_pct: number;
  started_at: string | null;
  finished_at: string | null;
  is_synthetic: boolean;
  snapshot_id: string | null;
  last_good_snapshot_id: string | null;
  error_details: string | null;
  warnings: string[];
  steps: Array<{
    index: number;
    name: string;
    status: string;
    message: string | null;
  }>;
}
