import { useI18n } from "../i18n";

export type Counting = "routes" | "declarations";

export function CountingRule({ value, onChange }: { value: Counting; onChange: (mode: Counting) => void }) {
  const { chinese } = useI18n();
  return (
    <label className="ml-auto inline-flex items-center gap-2 text-xs text-[#486581]">
      {chinese ? "统计口径" : "Counting"}
      <select className="rounded-sm border border-[#cbd5e1] bg-white px-2 py-1.5 font-medium text-[#102a43]"
        value={value} onChange={event => onChange(event.target.value as Counting)}>
        <option value="routes">{chinese ? "单向去重" : "One side per route"}</option>
        <option value="declarations">{chinese ? "双方申报" : "All declarations"}</option>
      </select>
    </label>
  );
}
