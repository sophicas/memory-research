import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import countries from "i18n-iso-countries";
import { CorridorHistory } from "../components/CorridorHistory";
import { useI18n } from "../i18n";
import { corridorPath, validScope } from "../lib/corridor";

export default function CorridorPage() {
  const { pair = "" } = useParams();
  const [scope] = useSearchParams();
  const { chinese } = useI18n();
  const tr = (en:string, zh:string) => chinese ? zh : en;
  const [message, setMessage] = useState<"copied" | "manual">();
  const [origin,destination] = pair.split("-");
  if (!/^[A-Z]{3}-[A-Z]{3}$/.test(pair) || origin === destination || !validScope(scope)) {
    return <p role="alert">{tr("Invalid corridor or date range.", "走廊或日期范围无效。")} <Link className="underline" to="/">{tr("Overview","总览")}</Link></p>;
  }
  const path = corridorPath(origin,destination,scope);
  const query = path.split("?")[1] ?? "";
  const product = scope.get("hs6");
  const codes = product ? [product] : ["854232","852351","847330"];
  const a = countries.alpha3ToAlpha2(origin);
  const b = countries.alpha3ToAlpha2(destination);
  const trade = (from:string, to:string, code:string) => {
    const params = new URLSearchParams(query);
    params.delete("hs6");
    params.set("hs_code",code);
    params.set("origin",from);
    params.set("destination",to);
    params.set("counting","routes");
    return "/trade?" + params;
  };
  return <article className="mx-auto max-w-3xl space-y-4">
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div><h1 className="font-editorial text-2xl">{origin} ↔ {destination}</h1>
        <p className="text-xs text-slate-600">{product === "core" ? "854232 + 852351" : codes.join(" · ")}</p>
      </div>
      <div className="flex flex-wrap items-center gap-3 text-sm text-blue-800">
        <Link to={corridorPath(destination,origin,scope)} onClick={()=>setMessage(undefined)}>{tr("Swap A and B","交换 A 和 B")}</Link>
        <button className="rounded border border-blue-200 bg-white px-3 py-2" onClick={async ()=>{
          try {
            await navigator.clipboard.writeText(new URL(path,location.origin).href);
            setMessage("copied");
          } catch { setMessage("manual"); }
        }}>{tr("Copy link","复制链接")}</button>
        <span role="status">{message === "copied" ? tr("Copied","已复制") : message === "manual" ? tr("Copy the browser address","请复制浏览器地址") : ""}</span>
      </div>
    </header>
    <div className="rounded-lg bg-[#0b2034] p-4 text-xs text-slate-200 tabular-nums">
      <CorridorHistory key={path} standalone selected={[origin]} route={{origin,destination}} query={query} chinese={chinese}/>
    </div>
    {a && b && <section className="space-y-2 text-sm">
      <h2 className="font-semibold">{tr("Inspect trade records","查看贸易记录")}</h2>
      {codes.map(code=><div key={code} className="flex flex-wrap gap-4">
        <span>{code === "core" ? "854232 + 852351" : code}</span>
        <Link className="text-blue-800 underline" to={trade(a,b,code)}>{origin} → {destination}</Link>
        <Link className="text-blue-800 underline" to={trade(b,a,code)}>{destination} → {origin}</Link>
      </div>)}
    </section>}
    <footer className="flex gap-4 text-xs text-blue-800">
      <Link to="/evidence">{tr("Data Sources & Downloads","数据来源与下载")}</Link>
      <Link to="/methodology">{tr("Methodology","方法说明")}</Link>
    </footer>
  </article>;
}
