import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { I18nProvider } from "./i18n";
import { api } from "./lib/api";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { Layout } from "./components/Layout";
import { OverviewPage } from "./pages/OverviewPage";
const IndustryPage = lazy(() => import("./pages/IndustryPage").then((module) => ({ default: module.IndustryPage })));
const HistoryPage = lazy(() => import("./pages/HistoryPage").then((module) => ({ default: module.HistoryPage })));
const TradePage = lazy(() => import("./pages/TradePage").then((module) => ({ default: module.TradePage })));
const MirrorPage = lazy(() => import("./pages/MirrorPage").then((module) => ({ default: module.MirrorPage })));
const EvidencePage = lazy(() => import("./pages/EvidencePage").then((module) => ({ default: module.EvidencePage })));
const MethodologyPage = lazy(() => import("./pages/MethodologyPage").then((module) => ({ default: module.MethodologyPage })));
const BriefingPage = lazy(() => import("./pages/BriefingPage").then((module) => ({ default: module.BriefingPage })));
const OperatorPage = lazy(() => import("./pages/OperatorPage").then((module) => ({ default: module.OperatorPage })));
import type { HealthResponse } from "./types";

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState<boolean>(true);

  const loadHealth = useCallback(() => {
    setHealthLoading(true);
    api
      .health()
      .then((data) => {
        setHealth(data);
        setHealthLoading(false);
      })
      .catch(() => {
        setHealth((prev) => prev ?? null);
        setHealthLoading(false);
      });
  }, []);

  useEffect(() => {
    loadHealth();
  }, [loadHealth]);

  return (
    <I18nProvider>
      <BrowserRouter>
        <Layout health={health} healthLoading={healthLoading}>
          <ErrorBoundary>
            <Suspense fallback={<div className="min-h-[50vh] grid place-items-center text-sm text-[#486581]">Loading…</div>}>
              <Routes>
                <Route path="/" element={<OverviewPage />} />
                <Route path="/industry" element={<IndustryPage />} />
                <Route path="/history" element={<HistoryPage />} />
                <Route path="/trade" element={<TradePage />} />
                <Route path="/mirror" element={<MirrorPage />} />
                <Route path="/evidence" element={<EvidencePage />} />
                <Route path="/methodology" element={<MethodologyPage />} />
                <Route path="/briefing" element={<BriefingPage />} />
                <Route path="/operator" element={<OperatorPage onSnapshotUpdated={loadHealth} />} />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </Suspense>
          </ErrorBoundary>
        </Layout>
      </BrowserRouter>
    </I18nProvider>
  );
}

export default App;
