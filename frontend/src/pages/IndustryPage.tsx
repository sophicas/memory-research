import { useI18n } from "../i18n";

export function IndustryPage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);

  return (
    <div className="space-y-6">
      <header className="border-b border-[#dde2e8] pb-4">
        <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#486581]">
          {tr("Industry", "行业")}
        </p>
        <h1 className="mt-1 font-editorial text-2xl sm:text-[28px] text-[#051c2c] tracking-tight leading-tight">
          {tr("Industry", "行业")}
        </h1>
      </header>
      <div className="rounded-sm border border-dashed border-[#c2cbd6] bg-white p-12 text-center text-sm text-[#64748b]">
        {tr("No content configured yet.", "暂无内容。")}
      </div>
    </div>
  );
}
