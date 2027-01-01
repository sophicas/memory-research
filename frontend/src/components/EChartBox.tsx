import { ChartChoices, ChartWindow, control } from "./ChartControls";
import { useI18n } from "../i18n";
import { useEffect, useRef, useState } from "react";
import * as echarts from "echarts/core";
import { BarChart, HeatmapChart, LineChart, PieChart } from "echarts/charts";
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { EChartsCoreOption } from "echarts/core";

echarts.use([
  BarChart,
  LineChart,
  PieChart,
  HeatmapChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  DataZoomComponent,
  VisualMapComponent,
  CanvasRenderer,
]);

interface EChartBoxProps {
  option: EChartsCoreOption;
  height?: number | string;
  className?: string;
}

function CanvasChart({ option, height = 300, className = "" }: EChartBoxProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const chart = echarts.init(el, undefined, { renderer: "canvas" });
    chartRef.current = chart;

    const ro = new ResizeObserver(() => {
      chart.resize();
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (chartRef.current) {
      chartRef.current.setOption(option, { notMerge: true });
    }
  }, [option]);

  return <div ref={containerRef} style={{ width: "100%", height }} className={className} />;
}

// All dashboard plots use a single coordinate system and inline series data.
type Datum = {name?:string; value?:number[]};
type Axis = {type?:string; data?:string[]};
type Plot = {id?:string; type:string; name?:string; data:unknown[]; itemStyle?:{color?:string}; lineStyle?:{color?:string}};
const palette = ["#0f766e","#334e68","#2251ff","#7c56ad","#0284c7","#64748b"];
const unique = (names:string[])=>Array.from(new Set(names));

export function EChartBox(props:EChartBoxProps) {
  const {option} = props;
  const x = option.xAxis as Axis | undefined;
  const y = option.yAxis as Axis | undefined;
  const series = (option.series ?? []) as Plot[];
  const horizontal = y?.type==="category" && x?.type==="value";
  const heat = series[0]?.type==="heatmap";
  const pie = series[0]?.type==="pie";
  const labels = pie ? series[0].data.map(d=>String((d as Datum).name)) :
    (horizontal ? y : x)?.data ?? [];
  const time = labels.length>0 && labels.every(d=>/^\d{4}(-\d{2})?$/.test(d)) && unique(labels).length===labels.length;
  // A language switch changes display names, not which observations are selected.
  const names = time ? series.map(s=>s.id ?? s.name ?? "") : unique(labels);
  const rows = heat ? y?.data ?? [] : [];
  const resetKey = `${labels.join("\0")}\x01${rows.join("\0")}\x01${names.join("\0")}`;
  return <PlotFrame {...props}
    {...{series,labels,rows,time,horizontal,heat,pie,names,resetKey}}/>;
}

function PlotFrame({series,labels,rows,time,horizontal,heat,pie,names,resetKey,option,...props}:EChartBoxProps & {
  series:Plot[]; labels:string[]; rows:string[]; time:boolean; horizontal:boolean; heat:boolean; pie:boolean; names:string[]; resetKey:string;
}) {
  const {chinese} = useI18n();
  const tr = (a:string,b:string)=>chinese?b:a;
  const [hidden,setHidden] = useState<string[]>([]);
  const [hiddenRows,setHiddenRows] = useState<string[]>([]);
  const [kind,setKind] = useState("");
  const [expanded,setExpanded] = useState(false);
  const maxIndex = Math.max(0, labels.length - 1);
  const [range,setRange] = useState<[number,number]>([0, maxIndex]);
  const prevResetKey = useRef(resetKey);

  useEffect(() => {
    if (prevResetKey.current === resetKey) return;
    prevResetKey.current = resetKey;
    setHidden([]);
    setHiddenRows([]);
    setKind("");
    setExpanded(false);
    setRange([0, Math.max(0, labels.length - 1)]);
  }, [resetKey, labels.length]);

  const start = Math.min(Math.max(0, range[0]), maxIndex);
  const end = Math.min(Math.max(start, range[1]), maxIndex);
  const changed = !!(hidden.length || hiddenRows.length || kind || start || end!==maxIndex || expanded);
  const colors = Array.isArray(option.color) ? option.color as string[] : palette;
  const visible = labels.filter(l=>!hidden.includes(l));
  const visibleRows = rows.filter(r=>!hiddenRows.includes(r));
  const xAxisObj = (option.xAxis && typeof option.xAxis === "object" ? option.xAxis : {}) as Record<string, unknown>;
  const yAxisObj = (option.yAxis && typeof option.yAxis === "object" ? option.yAxis : {}) as Record<string, unknown>;
  const gridObj = (option.grid && typeof option.grid === "object" ? option.grid : {}) as Record<string, unknown>;
  const tooltipObj = (option.tooltip && typeof option.tooltip === "object" ? option.tooltip : {}) as Record<string, unknown>;
  const axes = heat ? {
    xAxis:{...xAxisObj,data:visible}, yAxis:{...yAxisObj,data:visibleRows},
  } : time || pie ? {} : horizontal ? {yAxis:{...yAxisObj,data:visible}} : {xAxis:{...xAxisObj,data:visible}};
  const plotted = series.map((s,i)=>{
    if (time) {
      const color = s.itemStyle?.color ?? s.lineStyle?.color ?? colors[i%colors.length];
      const type = kind || s.type;
      return {...s,type,smooth:false,showSymbol:start===end || end-start<20,
        itemStyle:{...s.itemStyle,color},barMaxWidth:36,
        ...(type==="line"?{lineStyle:{...s.lineStyle,color,width:2},connectNulls:false}:{})};
    }
    if (heat) {
      const data = s.data.flatMap(d=>{
        const [ix,iy,v] = (d as Datum).value!;
        const col=visible.indexOf(labels[ix]), row=visibleRows.indexOf(rows[iy]);
        return col<0 || row<0 ? [] : [{...(d as Datum), value:[col,row,v], source:[ix,iy,v]}];
      });
      return {...s,data};
    }
    if (pie) return {...s,center:["50%","50%"]};
    return {...s,data:s.data.filter((_,j)=>!hidden.includes(labels[j]))};
  });
  // ECharts legend selection uses current display names even when a series has an ID.
  const hiddenLabels = time
    ? series.filter((_,i)=>hidden.includes(names[i])).map(s=>s.name ?? "")
    : hidden;
  const plot = {
    ...option, ...axes, color:colors, series:plotted,
    animationDuration:180, animationDurationUpdate:140,
    animation:!window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    legend:{show:false,selected:Object.fromEntries(hiddenLabels.map(n=>[n,false]))},
    tooltip:{backgroundColor:"#fff",borderColor:"#cbd5e1",textStyle:{fontSize:12,color:"#102a43"},...tooltipObj,confine:true},
    ...(time ? {
      grid:{...gridObj,top:16,bottom:32,right:18},
      dataZoom:[{type:"inside",disabled:true,xAxisIndex:0,startValue:start,endValue:end,filterMode:"filter"}],
    }:{}),
  } as EChartsCoreOption;
  const label = time ? tr("Series","序列") : pie ? tr("Products","产品") :
    heat ? tr("Partners","贸易伙伴") : tr("Categories","类别");
  return <div className="min-w-0" data-chart={time?"time":heat?"matrix":pie?"composition":"ranking"}>
    <div className="my-2 flex flex-wrap items-center gap-1.5 border-b border-slate-100 pb-2 text-[11px] text-slate-600">
      {time && labels.length>1 && <ChartWindow dates={labels} start={start} end={end} onChange={(a,b)=>setRange([a,b])}/>}
      {time && <select className={control} aria-label={tr("Chart style","图表类型")} value={kind} onChange={e=>setKind(e.target.value)}>
        <option value="">{tr("Default","默认")}</option><option value="line">{tr("Lines","折线")}</option><option value="bar">{tr("Bars","柱状")}</option>
      </select>}
      <div className="ml-auto flex gap-1">
        <button className={control} type="button" aria-pressed={expanded} onClick={()=>setExpanded(!expanded)}>
          {expanded?tr("Compact","收起"):tr("Enlarge","放大")}
        </button>
        <button type="button" className={control+" disabled:opacity-50"} disabled={!changed} aria-label={tr("Reset chart","重置图表")}
          onClick={()=>{setHidden([]);setHiddenRows([]);setKind("");setRange([0,maxIndex]);setExpanded(false)}}>
          {tr("Reset","重置")}
        </button>
      </div>
      {(names.length>1 || rows.length>1) && <div className="flex w-full flex-wrap gap-x-4 gap-y-1">
        <ChartChoices label={label} names={names} labels={time ? series.map(s=>s.name ?? "") : undefined} hidden={hidden} onChange={setHidden}
          colors={time ? series.map((s,i)=>s.itemStyle?.color??s.lineStyle?.color??colors[i%colors.length]) : pie?colors:undefined}/>
        {heat && <ChartChoices label={tr("Reporters","申报方")} names={rows} hidden={hiddenRows} onChange={setHiddenRows}/>}
      </div>}
    </div>
    <CanvasChart {...props} height={expanded ? 460 : props.height} option={plot}/>
  </div>;
}
