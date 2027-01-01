/// <reference types="vite/client" />
// Bundle local URL references only. Images are requested on selection.
const assets = import.meta.glob<string>("../../node_modules/flag-icons/flags/4x3/*.svg", {
  eager:true, import:"default", query:"?url&no-inline",
});
export function flagUrl(code:string) {
  return assets["../../node_modules/flag-icons/flags/4x3/"+code.toLowerCase()+".svg"];
}

export const selectionColor = "#8ce5fa";

// Tiny islands and trading territories retain a visible marker and a larger click target.
export const smallEconomies = new Set([
  "HKG", "MAC", "SGP", "MCO", "LIE", "SMR", "VAT", "AND", "LUX", "BHR",
  "MDV", "SYC", "MUS", "COM", "CPV", "STP", "NRU", "TUV", "FSM",
  "PLW", "MHL", "KIR", "WSM", "TON", "FJI", "VUT", "SLB", "GUM",
  "MNP", "ASM", "COK", "NIU", "PYF", "NCL", "BMU", "BHS", "BRB",
  "GRD", "DMA", "ATG", "KNA", "LCA", "VCT", "CYM", "ABW", "CUW",
  "TCA", "VGB", "VIR", "AIA", "MSR", "MLT", "GIB", "IMN", "JEY", "GGY", "BLM", "MAF", "SXM", "FRO", "WLF", "SPM",
]);

// Point anchors only. No invented boundaries or reassignment to a parent country.
// https://developers.google.com/public-data/docs/canonical/countries_csv
import geography from "../../../config/geography/globe.json";

export const territoryAnchors = Object.fromEntries(
  Object.entries(geography.points).map(([code, [iso2, lon, lat, en, zh]]) =>
    [code, [String(iso2), Number(lon), Number(lat), String(en), String(zh)] as const] as const)
);
export const mapAliases: Record<string,string> = geography.aliases;
