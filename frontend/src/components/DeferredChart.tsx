import { lazy, Suspense, type ComponentProps } from "react";

const Chart = lazy(() => import("./EChartBox").then(module => ({default: module.EChartBox})));

export function EChartBox(props: ComponentProps<typeof Chart>) {
  return <Suspense fallback={<div aria-busy="true" style={{height: props.height ?? 300}}/>}>
    <Chart {...props}/>
  </Suspense>;
}
