import { useI18n } from "../i18n";

export function ProvisionalImports({ months, dark = false }: { months?: string[]; dark?: boolean }) {
  const { chinese } = useI18n();
  if (!months?.length) return null;
  return (
    <p className={dark ? "text-xs text-amber-200" : "text-xs text-amber-900 bg-amber-50 px-2 py-1"}>
      {chinese ? "日本进口 · 九位商品编码暂定数据" : "Japan imports · Provisional nine-digit data"}
      {" · "}{months.join(", ")}
    </p>
  );
}
