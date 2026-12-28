import { useCallback, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { I18nProvider } from "./i18n";
import { api } from "./lib/api";
import { Layout } from "./components/Layout";
import { OverviewPage } from "./pages/OverviewPage";
import { IndustryPage } from "./pages/IndustryPage";
import { HistoryPage } from "./pages/HistoryPage";
import { TradePage } from "./pages/TradePage";
import { MirrorPage } from "./pages/MirrorPage";
import { EvidencePage } from "./pages/EvidencePage";
import { MethodologyPage } from "./pages/MethodologyPage";
import { BriefingPage } from "./pages/BriefingPage";
import { OperatorPage } from "./pages/OperatorPage";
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
        </Layout>
      </BrowserRouter>
    </I18nProvider>
  );
}

export default App;
