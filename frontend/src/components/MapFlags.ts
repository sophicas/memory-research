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
export const territoryAnchors: Record<string,[string, number, number]> = {
  CCK:["CC",96.871,-12.164], CXR:["CX",105.690,-10.448], GIB:["GI",-5.345,36.138],
  GLP:["GP",-62.068,16.996], GUF:["GF",-53.126,3.934], MTQ:["MQ",-61.024,14.642],
  MYT:["YT",45.166,-12.828], REU:["RE",55.536,-21.115], SJM:["SJ",23.670,77.554],
  TKL:["TK",-171.856,-8.967],
};
