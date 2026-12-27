import React, { createContext, useContext } from "react";
import { en, type I18nDict } from "./en";

interface I18nContextValue {
  locale: "en";
  t: I18nDict;
  zhToggleEnabled: boolean;
  zhGatedReason: string;
}

const I18nContext = createContext<I18nContextValue>({
  locale: "en",
  t: en,
  zhToggleEnabled: false,
  zhGatedReason: en.app.zhGatedTooltip,
});

export function I18nProvider({ children }: { children: React.ReactNode }) {
  return (
    <I18nContext.Provider
      value={{
        locale: "en",
        t: en,
        zhToggleEnabled: false,
        zhGatedReason: en.app.zhGatedTooltip,
      }}
    >
      {children}
    </I18nContext.Provider>
  );
}

export function useI18n(): I18nContextValue {
  return useContext(I18nContext);
}
