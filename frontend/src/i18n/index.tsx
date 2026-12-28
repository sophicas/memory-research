import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { en } from "./en";

const zh = {
  ...en,
  app: { ...en.app, title: "全球存储产业情报", subtitle: "贸易与治理", realPartialBannerTitle: "真实数据 · 部分覆盖",
    syntheticBannerTitle: "模拟数据", noSnapshotBannerTitle: "未载入快照" },
  nav: { overview: "概览", trade: "贸易", mirror: "镜像对比", evidence: "证据", methodology: "方法",
    briefing: "简报", operator: "操作台", context: "产业周期", history: "历史面板" },
};

const I18nContext = createContext<{ t: typeof en | typeof zh; chinese: boolean; toggle: () => void }>({
  t: en, chinese: false, toggle: () => {},
});

export function I18nProvider({ children }: { children: ReactNode }) {
  const [chinese, setChinese] = useState(() => localStorage.getItem("language") === "zh-CN");
  useEffect(() => {
    document.documentElement.lang = chinese ? "zh-CN" : "en";
    localStorage.setItem("language", document.documentElement.lang);
  }, [chinese]);
  return <I18nContext.Provider value={{ t: chinese ? zh : en, chinese, toggle: () => setChinese(c => !c) }}>
    {children}
  </I18nContext.Provider>;
}

export function useI18n() { return useContext(I18nContext); }
