import countries from "i18n-iso-countries";
import { mapAliases } from "../components/MapFlags";

function shortCode(code: string) {
  if (code === "KOS") return "XK";
  const iso = Object.keys(mapAliases).find(alias=>mapAliases[alias]===code) ?? code;
  return countries.alpha3ToAlpha2(iso);
}

export function coverageProduct(scope: URLSearchParams) {
  const hs = scope.get("hs6");
  return hs && /^\d{6}$/.test(hs) ? hs : "854232";
}

// Coverage always audits the whole loaded calendar for one HS6.
export function coveragePath(hs6:string, from?:string, to?:string) {
  const origin = from && shortCode(from);
  const destination = to && shortCode(to);
  if ((from && !origin) || (to && !destination)) return null;
  const params = new URLSearchParams({tab:"coverage",hs6});
  if (origin) params.set("origin",origin);
  if (destination) params.set("destination",destination);
  if (origin && destination) params.set("pair",origin+"-"+destination);
  else params.set("gaps","1");
  return "/evidence?"+params;
}
