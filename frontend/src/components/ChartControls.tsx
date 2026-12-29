import { useI18n } from "../i18n";

export const control = "min-w-0 max-w-full rounded border border-slate-300 bg-white px-2 py-1 text-[11px] text-slate-700 hover:border-teal-600 focus-visible:outline-teal-700";

export function ChartChoices({names, hidden, onChange, label, colors, labels}: {
  names:string[]; hidden:string[]; onChange:(hidden:string[])=>void; label:string; colors?:string[]; labels?:string[];
}) {
  const {chinese} = useI18n();
  if (names.length<2) return null;
  const buttons = <div role="group" aria-label={label} className="flex flex-wrap items-center gap-1.5">
    {names.map((name,i)=>{
      const on = !hidden.includes(name);
      return <button key={name} type="button" aria-pressed={on}
        disabled={on && hidden.length===names.length-1}
        className={control+" inline-flex items-center gap-1.5 break-all aria-pressed:border-slate-200 aria-pressed:bg-slate-50 aria-pressed:text-slate-900"}
        onClick={()=>onChange(on ? [...hidden,name] : hidden.filter(n=>n!==name))}>
        <span aria-hidden="true" style={{background:on ? colors?.[i] ?? "#0f766e" : "transparent"}}
          className="size-2 shrink-0 rounded-sm border border-slate-400/50"/>
        <span className={on ? "" : "line-through"}>{labels?.[i] ?? name}</span>
      </button>;
    })}
    {hidden.length>0 && <button type="button" className="px-2 py-1 text-[11px] text-teal-800 underline" onClick={()=>onChange([])}>
      {chinese?"显示全部":"Show all"}
    </button>}
  </div>;
  return colors && names.length<=6 ? buttons : <details className="min-w-0 text-[11px] text-slate-700">
    <summary className="cursor-pointer py-1 font-medium">{label} · {names.length-hidden.length}/{names.length}</summary>
    {buttons}
  </details>;
}

export function ChartWindow({dates,start,end,onChange}:{
  dates:string[];start:number;end:number;onChange:(start:number,end:number)=>void;
}) {
  const {chinese} = useI18n();
  const annual = dates.every(d=>d.length===4);
  const last = dates.length-1;
  const spans = annual ? [3,5,10] : [3,6,12,24,36,60];
  function cutoff(span:number) {
    const [y,m] = dates[last].split("-").map(Number);
    const index = annual ? y : y*12+m-1;
    return dates.findIndex(d=>{
      const [year,month] = d.split("-").map(Number);
      return (annual ? year : year*12+month-1)>index-span;
    });
  }
  const options = spans.filter(n=>cutoff(n)>0);
  const preset = options.find(n=>end===last && start===cutoff(n));
  return <>
    <select className={control} aria-label={chinese?"图表区间":"Chart window"}
      value={start===0 && end===last ? "all" : preset ?? "custom"}
      onChange={e=>onChange(e.target.value==="all"?0:cutoff(Number(e.target.value)),last)}>
      <option value="all">{chinese?"全部时段":"Full range"}</option>
      {options.map(n=><option key={n} value={n}>{annual || n>=12 ? (annual?n:n/12)+(chinese?"年":"Y") : n+(chinese?"个月":"M")}</option>)}
      <option disabled value="custom">{chinese?"自定义":"Custom"}</option>
    </select>
    <div className="inline-flex max-w-full items-center gap-1 tabular-nums">
      <select aria-label={chinese?"图表起始":"Chart from"} className={control} value={start}
        onChange={e=>onChange(Number(e.target.value),end)}>
        {dates.slice(0,end+1).map((d,i)=><option key={d} value={i}>{d}</option>)}
      </select>
      <span>–</span>
      <select aria-label={chinese?"图表结束":"Chart to"} className={control} value={end}
        onChange={e=>onChange(start,Number(e.target.value))}>
        {dates.slice(start).map((d,i)=><option key={d} value={start+i}>{d}</option>)}
      </select>
    </div>
  </>;
}
