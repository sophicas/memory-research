import countries from "i18n-iso-countries";

const products = new Set(["854232", "852351", "847330", "848620", "848690", "847150", "847180", "core"]);
const aliases: Record<string,string> = {EL:"GR", UK:"GB", XS:"RS"};

export function corridorPath(a: string, b: string, scope: URLSearchParams) {
  const params = new URLSearchParams();
  for (const key of ["hs6", "date_from", "date_to"]) {
    const value = scope.get(key);
    if (value) params.set(key, value);
  }
  return "/corridor/" + a + "-" + b + (params.size ? "?" + params : "");
}

export function pairPath(a: string, b: string, product: string, dates?: URLSearchParams) {
  const from = countries.alpha2ToAlpha3(aliases[a] ?? a);
  const to = countries.alpha2ToAlpha3(aliases[b] ?? b);
  if (!from || !to || from === to || !products.has(product)) return null;
  const scope = new URLSearchParams(dates);
  scope.set("hs6", product);
  return corridorPath(from, to, scope);
}

export function validScope(scope: URLSearchParams) {
  const from = scope.get("date_from"), to = scope.get("date_to");
  const product = scope.get("hs6");
  return (!product || products.has(product)) && (!from || !to || from <= to)
    && [from,to].every(value => !value || /^(19|20)[0-9]{2}-(0[1-9]|1[0-2])$/.test(value));
}
