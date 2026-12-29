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
