import React, { useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { buildNavTarget } from "../lib/scopeParams";
import {
  AlertTriangle,
  Languages,
  Menu,
  Settings,
  X,
} from "lucide-react";
import { useI18n } from "../i18n";
import type { HealthResponse } from "../types";

interface LayoutProps {
  health: HealthResponse | null;
  healthLoading?: boolean;
  children: React.ReactNode;
}

const NAV_ITEMS = [
  { to: "/", labelKey: "overview" as const, end: true },
  { to: "/trade", labelKey: "trade" as const, end: false },
  { to: "/industry", labelKey: "context" as const, end: false },
  { to: "/mirror", labelKey: "mirror" as const, end: false },
  { to: "/evidence", labelKey: "evidence" as const, end: false },
  { to: "/methodology", labelKey: "methodology" as const, end: false },
];

export function Layout({ health, healthLoading = false, children }: LayoutProps) {
  const { t, chinese, toggle } = useI18n();
  const location = useLocation();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [mobileOpen, setMobileOpen] = useState(false);
  const menuButton = React.useRef<HTMLButtonElement>(null);
  React.useEffect(() => {
    if (!mobileOpen) return;
    const dismiss = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMobileOpen(false);
        menuButton.current?.focus();
      }
    };
    document.addEventListener("keydown", dismiss);
    return () => document.removeEventListener("keydown", dismiss);
  }, [mobileOpen]);

  const labelUpper = (health?.data_label ?? "").toUpperCase();
  const showSynthetic = !healthLoading && health?.is_synthetic === true;
  const showRealPartial = !healthLoading && !showSynthetic && labelUpper === "REAL_PARTIAL";
  const showNoSnapshot =
    !healthLoading && !showSynthetic && !showRealPartial && (!health || !health.snapshot_id || labelUpper === "NO_SNAPSHOT");

  return (
    <div className="min-h-screen flex flex-col bg-[#f7f8fa] text-[#132a42]">
      {/* Refined, unmistakable Synthetic Data Banner (muted ochre) */}
      {showSynthetic && (
        <div
          role="alert"
          className="no-print sticky top-0 z-50 border-b border-[#e5cfa0] border-l-4 border-l-[#9a6700] bg-[#fdf6e7] text-[#5c3d00] px-4 lg:px-6 py-1.5 text-xs flex flex-wrap items-center justify-center gap-x-3 gap-y-1"
        >
          <span className="inline-flex items-center gap-1.5 font-semibold tracking-wider uppercase text-[11px]">
            <AlertTriangle className="h-3.5 w-3.5 text-[#9a6700] shrink-0" aria-hidden="true" />
            {tr("SYNTHETIC BASE SNAPSHOT", "基础快照为模拟数据")}
          </span>
          <span className="text-[#6b4a0e] hidden md:inline">
            {tr("Do not cite demo figures. Historical series and company filings have separate sources.",
              "请勿引用模拟数据。历史序列及公司披露数据另有来源。")}
          </span>
          {health?.snapshot_id && (
            <span className="code-mono text-[10px] rounded-sm bg-[#f5e7c4] px-1.5 py-0.5 border border-[#e0c48a] text-[#5c3d00]">
              {health.snapshot_id}
            </span>
          )}
        </div>
      )}

      {/* Muted Slate No-Snapshot Banner */}
      {showNoSnapshot && (
        <div
          role="alert"
          className="no-print sticky top-0 z-50 border-b border-[#cbd5e1] border-l-4 border-l-[#64748b] bg-[#f1f5f9] text-[#334e68] px-4 lg:px-6 py-1.5 text-xs flex flex-wrap items-center justify-center gap-x-3 gap-y-1"
        >
          <span className="inline-flex items-center gap-1.5 font-semibold tracking-wider uppercase text-[11px]">
            <AlertTriangle className="h-3.5 w-3.5 text-[#64748b] shrink-0" aria-hidden="true" />
            {t.app.noSnapshotBannerTitle}
          </span>
          <span className="hidden md:inline">
            {health?.banner_text ?? t.app.noSnapshotBannerDesc}
          </span>
        </div>
      )}

      {/* Executive Deep Navy-Slate Header Bar */}
      <header className="no-print bg-[#051c2c] text-white border-b border-[#102a43] px-3 lg:px-5 h-14 flex items-center justify-between gap-2 xl:gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <button
            type="button"
            ref={menuButton} aria-expanded={mobileOpen} aria-controls={mobileOpen ? "mobile-navigation" : undefined}
            onClick={() => setMobileOpen((v) => !v)}
            className="xl:hidden grid place-items-center size-11 shrink-0 p-1.5 rounded-sm border border-white/20 text-slate-200 hover:bg-white/10"
            aria-label={tr("Toggle navigation menu", "切换导航菜单")}
          >
            {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
          <div className="min-w-0 sm:whitespace-nowrap">
            <div className="font-editorial text-[14px] xl:text-[15px] tracking-tight text-white leading-tight">
              {t.app.title}
            </div>
            <div className="hidden min-[420px]:block text-[10px] uppercase tracking-[0.09em] text-slate-300/90 leading-tight mt-0.5">
              {t.app.subtitle}
              <span className="hidden 2xl:inline code-mono tracking-normal normal-case text-slate-400">
                {" "}• {window.location.host}
              </span>
            </div>
          </div>
        </div>

        {/* Minimal Underline Desktop Nav */}
        <nav aria-label={tr("Primary navigation", "主导航")} className="hidden xl:flex items-stretch h-full gap-0.5 xl:gap-1.5 min-w-0">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={buildNavTarget(item.to, location.pathname, location.search)}
              end={item.end}
              className={({ isActive }) =>
                `inline-flex items-center px-1.5 xl:px-2.5 text-[11px] xl:text-xs font-medium tracking-wide whitespace-nowrap border-b-2 transition-colors ${
                  isActive
                    ? "border-[#2251ff] text-white"
                    : "border-transparent text-slate-300 hover:text-white hover:border-slate-500"
                }`
              }
            >
              {t.nav[item.labelKey]}
            </NavLink>
          ))}
        </nav>

        {/* Gate Badge & Gated ZH-CN Toggle */}
        <div className="flex items-center gap-1.5 shrink-0">
          <span className="hidden 2xl:inline-flex items-center rounded-sm border border-white/20 bg-white/5 px-1.5 py-0.5 text-[10px] tracking-wide text-slate-200 code-mono whitespace-nowrap">
            {health?.gate_1_approved ? tr("GATE 1: OPEN", "GATE 1：已开启") : tr("GATE 1: CLOSED", "GATE 1：已关闭")}
          </span>
          <button
            type="button"
            onClick={toggle}
            aria-label={chinese ? "EN · Switch to English" : "中文 · 切换中文"}
            aria-pressed={chinese}
            className="inline-flex min-h-11 min-w-11 items-center justify-center gap-1 rounded-sm border border-white/20 px-2 py-1 text-xs sm:min-h-0"
          >
            <Languages className="hidden sm:block h-3 w-3" />
            {chinese ? "EN" : "中文"}
          </button>
          <NavLink
            to="/operator" onClick={()=>setMobileOpen(false)}
            title={tr("Operator Console (testing / admin)", "操作台（测试 / 管理）")}
            aria-label={tr("Operator Console", "操作台")}
            className={({ isActive }) =>
              `inline-flex max-sm:size-11 items-center justify-center rounded-sm border p-1.5 transition-colors ${
                isActive
                  ? "border-[#2251ff] bg-[#2251ff]/20 text-white"
                  : "border-white/20 text-slate-300 hover:bg-white/10 hover:text-white"
              }`
            }
          >
            <Settings className="h-3.5 w-3.5" aria-hidden="true" />
          </NavLink>
        </div>
      </header>

      {/* Mobile Drawer Nav */}
      {mobileOpen && (
        <nav
          id="mobile-navigation" aria-label={tr("Mobile navigation", "移动端导航")}
          className="no-print xl:hidden border-b border-[#dde2e8] bg-white px-4 py-3 grid grid-cols-2 sm:grid-cols-4 gap-2"
        >
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.to}
              to={buildNavTarget(item.to, location.pathname, location.search)}
              end={item.end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center min-h-11 px-3 py-2 rounded-sm text-xs font-medium border ${
                  isActive
                    ? "bg-[#f1f4f8] text-[#051c2c] border-[#2251ff]"
                    : "text-[#486581] bg-white border-[#dde2e8] hover:text-[#051c2c]"
                }`
              }
            >
              {t.nav[item.labelKey]}
            </NavLink>
          ))}
        </nav>
      )}

      <main className="flex-1 w-full max-w-[1440px] mx-auto px-4 lg:px-8 py-6">
        {children}
      </main>

      <footer className="no-print border-t border-[#dde2e8] bg-white px-4 lg:px-8 py-3 text-[11px] text-[#64748b] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-3 flex-wrap">
          <span className="code-mono">{tr("Snapshot:", "快照：")} {health?.snapshot_id ?? "none"}</span>
          <span className="text-[#c2cbd6]">|</span>
          {showRealPartial && <span>{tr("Partial coverage · See Evidence for sources", "部分数据 · 来源见证据页")}</span>}
          <span className="code-mono">{tr("Data Label:", "数据标签：")} {health?.data_label ?? "UNKNOWN"}</span>
          <span className="text-[#c2cbd6]">|</span>
          <span>Natural Earth 1:50m (ADM0_A3 / ISO_A3_EH)</span>
        </div>
        <div>
          {tr(
            "Read-only research dashboard · Personal non-commercial classification",
            "只读研究仪表板 · 个人非商业分类"
          )}
        </div>
      </footer>
    </div>
  );
}
