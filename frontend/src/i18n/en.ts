export const en = {
  app: {
    title: "Memory Industry Intelligence",
    subtitle: "Global Trade & Governance",
    localhostOnly: "Localhost 127.0.0.1:8000",
    gate1Closed: "Gate 1 Closed (No Live Pulls)",
    syntheticBannerTitle: "SYNTHETIC DATA — DEMO FIXTURE",
    syntheticBannerDesc:
      "Offline test observations only. Numbers shown are fabricated fixtures and MUST NOT be cited as real trade evidence.",
    realPartialBannerTitle: "LIVE PARTIAL DATA — WAVE 1",
    realPartialBannerDesc:
      "Keyless partial coverage only (EU + SG + ECB non-TWD). NOT complete global trade totals.",
    noSnapshotBannerTitle: "NO SNAPSHOT LOADED",
    noSnapshotBannerDesc:
      "No promoted last_good snapshot is active. Build a demo or Wave 1 snapshot to populate views.",
    zhGatedTooltip: "Gated on maintainer-approved ZH-CN glossary (docs/methodology/glossary-en-zh.yaml)",
  },
  nav: {
    overview: "Overview",
    context: "Industry",
    history: "History",
    trade: "Trade Explorer",
    mirror: "Mirror Compare",
    evidence: "Evidence & Leads",
    methodology: "Methodology",
    briefing: "Briefing Preview",
    operator: "Operator Console",
  },
  overview: {
    title: "Executive Overview",
    mapTitle: "Global Memory Trade Footprint (Natural Earth 1:50m)",
    mapJoinBadge: "Joined on ADM0_A3 / ISO_A3_EH (never ISO_A2)",
    nonMappableTitle: "Non-Mappable Side Rail",
    topCorridors: "Top Bilateral Corridors",
    monthlyTrend: "Monthly Trade Trend (USD)",
    alertsTitle: "Validation & Stale Alerts",
    deferredTitle: "Deferred Modules (Phase 8 / Out of V1 Scope)",
  },
  trade: {
    title: "Trade Explorer",
    subtitle: "11 composable filters with URL bookmark sync and frozen-header analytical grid",
    resetFilters: "Reset All Filters",
  },
  mirror: {
    title: "Mirror Comparison Explorer",
    subtitle: "Strict 8-key paired flows • FOB & CIF kept explicitly separate • No silent reconciliation",
  },
  evidence: {
    title: "Qualitative Evidence & Discovery Leads",
    subtitle: "Strictly isolated from numeric trade totals • X API v2 remains BLOCKED pending paid tier approval",
  },
  methodology: {
    title: "Methodology, Validation & Glossary",
    subtitle: "Formulas, all 21 validation rules (VR-01..VR-21), geography rules, and draft EN/ZH-CN glossary",
  },
  briefing: {
    title: "Executive Briefing Preview",
    subtitle: "Warm-paper 14-section report pinned to the active snapshot with explicit evidence tags",
  },
  operator: {
    title: "Operator Console",
    subtitle: "Snapshots, 13-step async refresh, quarantine queue, hash-chained audit log, and source matrix",
  },
} as const;

export type I18nDict = typeof en;
