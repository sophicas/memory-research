import React, { useState } from "react";
import { NavLink } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  FileText,
  GitCompare,
  Globe2,
  Languages,
  LayoutDashboard,
  Menu,
  ShieldCheck,
  Table2,
  X,
} from "lucide-react";
import { useI18n } from "../i18n";
import type { HealthResponse } from "../types";

interface LayoutProps {
  health: HealthResponse | null;
  children: React.ReactNode;
}

const NAV_ITEMS = [
  { to: "/", labelKey: "overview" as const, icon: LayoutDashboard, end: true },
  { to: "/trade", labelKey: "trade" as const, icon: Table2, end: false },
  { to: "/mirror", labelKey: "mirror" as const, icon: GitCompare, end: false },
  { to: "/evidence", labelKey: "evidence" as const, icon: ShieldCheck, end: false },
  { to: "/methodology", labelKey: "methodology" as const, icon: BookOpen, end: false },
  { to: "/briefing", labelKey: "briefing" as const, icon: FileText, end: false },
  { to: "/operator", labelKey: "operator" as const, icon: Activity, end: false },
];

export function Layout({ health, children }: LayoutProps) {
  const { t, zhGatedReason } = useI18n();
  const [mobileOpen, setMobileOpen] = useState(false);

  const isSynthetic = health?.is_synthetic ?? true;

  return (
    <div className="min-h-screen flex flex-col bg-[#0b0f17] text-slate-100">
      {/* Unmistakable Synthetic Banner — ALWAYS shown when synthetic */}
      {isSynthetic && (
        <div
          role="alert"
          className="no-print sticky top-0 z-50 border-b border-amber-500/70 bg-amber-400 text-amber-950 px-4 py-2 text-xs sm:text-sm font-semibold flex flex-wrap items-center justify-center gap-x-3 gap-y-1 shadow-md"
        >
          <span className="inline-flex items-center gap-1.5 tracking-wide uppercase">
            <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden="true" />
            {t.app.syntheticBannerTitle}
          </span>
          <span className="font-normal text-amber-950/90 hidden md:inline">
            {t.app.syntheticBannerDesc}
          </span>
          {health?.snapshot_id && (
            <span className="code-mono text-[11px] rounded bg-amber-950/15 px-1.5 py-0.5 border border-amber-950/25">
              {health.snapshot_id}
            </span>
          )}
        </div>
      )}

      {/* Top Executive Navigation Bar */}
      <header className="no-print border-b border-[#243248] bg-[#0f172a]/95 backdrop-blur px-4 lg:px-6 h-14 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            className="lg:hidden p-1.5 rounded border border-[#243248] text-slate-300 hover:bg-slate-800"
            aria-label="Toggle navigation menu"
          >
            {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
          <Globe2 className="h-5 w-5 text-sky-400 shrink-0" aria-hidden="true" />
          <div className="min-w-0">
            <div className="text-sm font-semibold tracking-tight truncate text-slate-50">
              {t.app.title}
            </div>
            <div className="text-[11px] text-slate-400 truncate hidden sm:block">
              {t.app.subtitle} • <span className="code-mono">{t.app.localhostOnly}</span>
            </div>
          </div>
        </div>

        {/* Desktop Nav */}
        <nav aria-label="Primary navigation" className="hidden lg:flex items-center gap-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  `inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap ${
                    isActive
                      ? "bg-sky-500/20 text-sky-300 border border-sky-400/40"
                      : "text-slate-300 hover:text-white hover:bg-slate-800/80 border border-transparent"
                  }`
                }
              >
                <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>{t.nav[item.labelKey]}</span>
              </NavLink>
            );
          })}
        </nav>

        {/* Status & Gated ZH-CN Toggle */}
        <div className="flex items-center gap-2 shrink-0">
          <span className="hidden xl:inline-flex items-center gap-1.5 rounded border border-amber-500/40 bg-amber-500/10 px-2 py-1 text-[11px] text-amber-300 code-mono">
            {health?.gate_1_approved ? "GATE 1: OPEN" : "GATE 1: CLOSED"}
          </span>
          <button
            type="button"
            disabled
            title={zhGatedReason}
            aria-label={`ZH-CN toggle disabled: ${zhGatedReason}`}
            className="inline-flex items-center gap-1 rounded border border-[#243248] bg-slate-900/60 px-2 py-1 text-[11px] text-slate-400 cursor-not-allowed opacity-80"
          >
            <Languages className="h-3.5 w-3.5" aria-hidden="true" />
            <span className="font-medium text-slate-200">EN</span>
            <span>/</span>
            <span className="line-through">中文</span>
          </button>
        </div>
      </header>

      {/* Mobile Drawer Nav */}
      {mobileOpen && (
        <nav
          aria-label="Mobile navigation"
          className="no-print lg:hidden border-b border-[#243248] bg-[#0f172a] px-4 py-3 grid grid-cols-2 sm:grid-cols-4 gap-2"
        >
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `inline-flex items-center gap-2 px-3 py-2 rounded-md text-xs font-medium ${
                    isActive
                      ? "bg-sky-500/20 text-sky-300 border border-sky-400/40"
                      : "text-slate-300 bg-slate-900/60 border border-[#243248]"
                  }`
                }
              >
                <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                <span>{t.nav[item.labelKey]}</span>
              </NavLink>
            );
          })}
        </nav>
      )}

      <main className="flex-1 w-full max-w-[1600px] mx-auto px-4 lg:px-6 py-5">
        {children}
      </main>

      <footer className="no-print border-t border-[#243248] bg-[#0f172a]/70 px-4 lg:px-6 py-3 text-[11px] text-slate-400 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3 flex-wrap">
          <span className="code-mono">Snapshot: {health?.snapshot_id ?? "none"}</span>
          <span>•</span>
          <span className="code-mono">Data Label: {health?.data_label ?? "UNKNOWN"}</span>
          <span>•</span>
          <span>Natural Earth 1:50m (ADM0_A3 / ISO_A3_EH)</span>
        </div>
        <div>
          Read-only localhost application • Personal non-commercial research classification
        </div>
      </footer>
    </div>
  );
}
