import { lazy, Suspense } from 'react';
import type { Config, Data, Layout } from 'plotly.js';

// Plotly is large: load it only when a chart is on screen.
const Plot = lazy(async () => {
  const [{ default: createPlotlyComponent }, { default: Plotly }] = await Promise.all([
    import('react-plotly.js/factory'),
    import('plotly.js-dist-min'),
  ]);
  return { default: createPlotlyComponent(Plotly as never) };
});

const BASE_LAYOUT: Partial<Layout> = {
  margin: { l: 48, r: 16, t: 24, b: 40 },
  font: { family: 'Inter Variable, sans-serif', size: 12, color: '#111827' },
  paper_bgcolor: 'rgba(0,0,0,0)',
  plot_bgcolor: 'rgba(0,0,0,0)',
  autosize: true,
};

export function PlotlyChart({
  data,
  layout,
  height = 320,
  label,
}: {
  data: Data[];
  layout?: Partial<Layout>;
  height?: number;
  label: string;
}) {
  const config: Partial<Config> = { displaylogo: false, responsive: true, displayModeBar: false };
  return (
    <div role="img" aria-label={label}>
      <Suspense fallback={<div className="center-screen">Loading chart…</div>}>
        <Plot
          data={data}
          layout={{ ...BASE_LAYOUT, ...layout }}
          config={config}
          style={{ width: '100%', height }}
          useResizeHandler
        />
      </Suspense>
    </div>
  );
}
