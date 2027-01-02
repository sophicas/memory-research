// Compatible HS6 / date / counting query parameter transfer between Overview (/) and Trade (/trade).
// Only carry parameters with verified shared semantics; never overwrite explicit direct-link
// values or leak unsupported filters (e.g. origin/destination/source_id/dram/flash) into Overview.

export const OVERVIEW_HS6_CODES = new Set([
  "core",
  "854232",
  "852351",
  "847330",
  "848620",
  "848690",
  "847150",
  "847180",
]);

const PRODUCT_GROUP_TO_HS6: Record<string, string> = {
  memory: "854232",
  ssd: "852351",
  parts: "847330",
};

const YEAR_MONTH_RE = /^(19|20)\d{2}-(0[1-9]|1[0-2])$/;

export function validYearMonth(value: string | null | undefined): string {
  const trimmed = (value ?? "").trim();
  return YEAR_MONTH_RE.test(trimmed) ? trimmed : "";
}

export function normalizeDateRange(
  rawFrom: string | null | undefined,
  rawTo: string | null | undefined
): { dateFrom: string; dateTo: string } {
  const dateFrom = validYearMonth(rawFrom);
  const dateTo = validYearMonth(rawTo);
  if (dateFrom && dateTo && dateFrom > dateTo) {
    return { dateFrom: "", dateTo: "" };
  }
  return { dateFrom, dateTo };
}

export function compatibleHs6FromParams(params: URLSearchParams): string {
  const direct = (params.get("hs6") ?? params.get("hs_code") ?? "").trim();
  if (OVERVIEW_HS6_CODES.has(direct)) return direct;
  const group = (params.get("product_group") ?? "").trim().toLowerCase();
  return PRODUCT_GROUP_TO_HS6[group] ?? "";
}

export function compatibleCountingFromParams(params: URLSearchParams): "routes" | "declarations" | null {
  const val = (params.get("counting") ?? "").trim();
  return val === "routes" || val === "declarations" ? val : null;
}

/** Build a header nav link preserving compatible HS6/date/counting between Overview and Trade. */
export function buildNavTarget(
  targetPath: string,
  currentPathname: string,
  currentSearch: string
): string {
  const isFromOverview = currentPathname === "/";
  const isFromTrade = currentPathname === "/trade";
  if (!isFromOverview && !isFromTrade) return targetPath;

  const current = new URLSearchParams(currentSearch);
  const hs6 = compatibleHs6FromParams(current);
  const { dateFrom, dateTo } = normalizeDateRange(current.get("date_from"), current.get("date_to"));
  const counting = compatibleCountingFromParams(current);

  if (targetPath === "/trade") {
    const next = new URLSearchParams();
    if (counting && counting !== "routes") next.set("counting", counting);
    if (dateFrom) next.set("date_from", dateFrom);
    if (dateTo) next.set("date_to", dateTo);
    if (hs6) next.set("hs_code", hs6);
    const qs = next.toString();
    return qs ? `/trade?${qs}` : "/trade";
  }

  if (targetPath === "/") {
    const next = new URLSearchParams();
    if (counting && counting !== "routes") next.set("counting", counting);
    if (dateFrom) next.set("date_from", dateFrom);
    if (dateTo) next.set("date_to", dateTo);
    if (hs6) next.set("hs6", hs6);
    const qs = next.toString();
    return qs ? `/?${qs}` : "/";
  }

  return targetPath;
}
