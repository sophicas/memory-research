import { economyName } from "../economyNames";

const enDisplay =
  typeof Intl !== "undefined" && "DisplayNames" in Intl
    ? new Intl.DisplayNames(["en"], { type: "region" })
    : null;
const zhDisplay =
  typeof Intl !== "undefined" && "DisplayNames" in Intl
    ? new Intl.DisplayNames(["zh-CN"], { type: "region" })
    : null;

const OVERRIDE_EN: Record<string, string> = {
  TW: "Taiwan",
  KR: "South Korea",
  HK: "Hong Kong",
  MO: "Macao",
  VN: "Vietnam",
  TR: "Türkiye",
  CZ: "Czechia",
  NL: "Netherlands",
  GB: "United Kingdom",
  US: "United States",
};

const OVERRIDE_ZH: Record<string, string> = {
  TW: "中国台湾",
  HK: "中国香港",
  MO: "中国澳门",
  KR: "韩国",
  US: "美国",
  GB: "英国",
  NL: "荷兰",
};

export function iso2ToFlag(code: string): string {
  const cc = code.trim().toUpperCase();
  if (!/^[A-Z]{2}$/.test(cc)) return "🌐";
  // Eurostat uses EL for Greece and UK for United Kingdom
  const normalized = cc === "EL" ? "GR" : cc === "UK" ? "GB" : cc;
  return String.fromCodePoint(
    127397 + normalized.charCodeAt(0),
    127397 + normalized.charCodeAt(1)
  );
}

export function iso2ToName(code: string, chinese: boolean): string {
  const cc = code.trim().toUpperCase();
  const normalized = cc === "EL" ? "GR" : cc === "UK" ? "GB" : cc;
  if (chinese && OVERRIDE_ZH[normalized]) return OVERRIDE_ZH[normalized];
  if (!chinese && OVERRIDE_EN[normalized]) return OVERRIDE_EN[normalized];
  try {
    const resolved = (chinese ? zhDisplay : enDisplay)?.of(normalized);
    if (resolved && resolved !== normalized) return resolved;
  } catch {
    // ignore invalid region codes
  }
  return economyName(normalized, normalized, chinese);
}

export function formatCountryOption(code: string, chinese: boolean): string {
  const cc = code.trim().toUpperCase();
  const flag = iso2ToFlag(cc);
  const name = iso2ToName(cc, chinese);
  return name === cc ? `${flag} ${cc}` : `${flag} ${name} (${cc})`;
}

export const HS6_NAMES: Record<string, { en: string; zh: string }> = {
  "854232": { en: "Memory ICs (DRAM / NAND / HBM)", zh: "存储芯片 (DRAM / NAND / HBM)" },
  "852351": { en: "Solid-State / Flash Storage (SSD)", zh: "固态硬盘 / 闪存存储 (SSD)" },
  "847330": { en: "Memory Modules & Parts (DIMMs)", zh: "内存模组及零部件 (DIMMs)" },
  "854231": { en: "Processors & Controllers", zh: "处理器及控制器" },
  "854239": { en: "Other Electronic ICs", zh: "其他集成电路" },
  "8486": { en: "Semiconductor Equipment", zh: "半导体制造设备" },
};

export function hs6Label(code: string, chinese: boolean): string {
  const hit = HS6_NAMES[code.trim()];
  if (!hit) return code;
  return `${code} · ${chinese ? hit.zh : hit.en}`;
}
