// Interactive Plotly chart; plotly.js is loaded on demand so the Studio pages stay light.
import { useEffect, useRef } from "react";
import type { Fig } from "../analysisApi";

let plotly: Promise<any> | null = null;
const load = () => (plotly ??= import("plotly.js-dist-min").then((m: any) => m.default ?? m));

export default function Plot({ fig, height }: { fig: Fig | null | undefined; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!fig || !ref.current) return;
    let alive = true;
    const el = ref.current;
    load().then((P) => {
      if (!alive) return;
      P.react(el, fig.data, { ...fig.layout, autosize: true, ...(height ? { height } : {}) },
        { displaylogo: false, responsive: true, modeBarButtonsToRemove: ["select2d", "lasso2d", "autoScale2d"] });
    });
    return () => { alive = false; };
  }, [fig, height]);
  useEffect(() => () => { if (ref.current) load().then((P) => P.purge(ref.current)); }, []);
  return <div className="zb-plot" ref={ref} />;
}
