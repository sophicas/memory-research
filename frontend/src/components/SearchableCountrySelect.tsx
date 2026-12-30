import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Search, X } from "lucide-react";
import { formatCountryOption, iso2ToFlag, iso2ToName } from "../lib/countryLabels";

interface SearchableCountrySelectProps {
  label: string;
  codes: string[];
  selected: string[];
  onChange: (next: string[]) => void;
  chinese: boolean;
  placeholder?: string;
}

export function SearchableCountrySelect({
  label,
  codes,
  selected,
  onChange,
  chinese,
  placeholder,
}: SearchableCountrySelectProps) {
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [open]);

  const sortedCodes = useMemo(() => {
    const uniq = Array.from(new Set(codes.map((c) => c.trim().toUpperCase()).filter(Boolean)));
    return uniq.sort((a, b) =>
      iso2ToName(a, chinese).localeCompare(iso2ToName(b, chinese))
    );
  }, [codes, chinese]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return sortedCodes;
    return sortedCodes.filter((c) => {
      const en = iso2ToName(c, false).toLowerCase();
      const zh = iso2ToName(c, true).toLowerCase();
      return c.toLowerCase().includes(q) || en.includes(q) || zh.includes(q);
    });
  }, [sortedCodes, query]);

  const selectedSet = useMemo(() => new Set(selected), [selected]);

  const toggle = (code: string) => {
    const next = new Set(selectedSet);
    if (next.has(code)) next.delete(code);
    else next.add(code);
    onChange(Array.from(next));
  };

  const buttonSummary =
    selected.length === 0
      ? placeholder ?? tr("All / Auto", "默认全部")
      : selected.length <= 2
      ? selected.map((c) => `${iso2ToFlag(c)} ${c}`).join(", ")
      : tr(`${selected.length} selected`, `已选 ${selected.length} 个`);

  return (
    <div ref={containerRef} className="relative inline-block text-xs">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="inline-flex items-center gap-1.5 rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-[#132a42] hover:bg-[#f8fafc] whitespace-nowrap"
      >
        <span className="font-semibold text-[#486581]">{label}:</span>
        <span className="code-mono">{buttonSummary}</span>
        <ChevronDown className="h-3.5 w-3.5 text-[#64748b]" aria-hidden="true" />
      </button>

      {open && (
        <div className="absolute left-0 z-40 mt-1 w-72 rounded-sm border border-[#c2cbd6] bg-white shadow-lg">
          <div className="flex items-center gap-1.5 border-b border-[#edf0f4] px-2.5 py-2">
            <Search className="h-3.5 w-3.5 text-[#64748b] shrink-0" aria-hidden="true" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={tr("Search name or code…", "搜索国家名或代码…")}
              autoFocus
              className="w-full text-xs outline-none text-[#132a42] placeholder:text-[#94a3b8]"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                className="text-[#94a3b8] hover:text-[#475569]"
                aria-label={tr("Clear search", "清空搜索")}
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
          <div className="flex items-center justify-between border-b border-[#edf0f4] bg-[#f8fafc] px-2.5 py-1 text-[10px]">
            <span className="text-[#64748b]">
              {tr(`${selected.length} selected`, `已选 ${selected.length} 项`)}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => onChange([])}
                className="text-[#b42318] hover:underline"
              >
                {tr("Clear", "清空")}
              </button>
              <button
                type="button"
                onClick={() => setOpen(false)}
                className="font-semibold text-[#2251ff] hover:underline"
              >
                {tr("Done", "完成")}
              </button>
            </div>
          </div>
          <ul className="max-h-60 overflow-y-auto divide-y divide-[#f1f5f9] py-1">
            {filtered.length === 0 ? (
              <li className="px-3 py-2 text-center text-[#94a3b8]">
                {tr("No matching countries", "无匹配国家/地区")}
              </li>
            ) : (
              filtered.map((code) => {
                const checked = selectedSet.has(code);
                return (
                  <li key={code}>
                    <label className="flex cursor-pointer items-center gap-2 px-2.5 py-1.5 hover:bg-[#f1f5f9]">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggle(code)}
                        className="accent-[#2251ff]"
                      />
                      <span className="truncate text-[#132a42]">
                        {formatCountryOption(code, chinese)}
                      </span>
                    </label>
                  </li>
                );
              })
            )}
          </ul>
        </div>
      )}
    </div>
  );
}
