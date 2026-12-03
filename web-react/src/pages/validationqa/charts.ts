import type { Data, Layout } from 'plotly.js';
import type { components } from '@/api/schema';

type Point = components['schemas']['TrendPoint'];
type Rolling = components['schemas']['RollingPoint'];
type Volume = components['schemas']['VolumePoint'];
type Reliability = components['schemas']['ReliabilityBin'];
type Conviction = components['schemas']['ConvictionBin'];

export interface Fig {
  data: Data[];
  layout: Partial<Layout>;
  height: number;
}

export const H_COLORS: Record<number, string> = { 5: '#2563EB', 21: '#7C3AED', 63: '#059669', 250: '#B45309' };
export const H_LABELS: Record<number, string> = { 5: '5-Day', 21: '21-Day', 63: '63-Day', 250: '250-Day' };
export const hColor = (h: number) => H_COLORS[h] ?? '#64748B';
export const hLabel = (h: number) => H_LABELS[h] ?? `${h}d`;
export const OUTCOME_LABELS: Record<string, string> = {
  strong_correct: 'Strong Correct',
  directionally_correct: 'Directionally Correct',
  flat_correct: 'Flat Correct',
  wrong_minor: 'Wrong (Minor)',
  wrong_significant: 'Wrong (Significant)',
};
export const OUTCOME_COLORS: Record<string, string> = {
  strong_correct: '#059669',
  directionally_correct: '#22C55E',
  flat_correct: '#94A3B8',
  wrong_minor: '#F59E0B',
  wrong_significant: '#EF4444',
};
export const REC_COLORS: Record<string, string> = {
  STRONG_BUY: '#059669',
  BUY: '#22C55E',
  HOLD: '#94A3B8',
  SELL: '#F59E0B',
  STRONG_SELL: '#EF4444',
};
const SCATTER_COLORS: Record<string, string> = { ...OUTCOME_COLORS, flat_correct: '#3B82F6', data_missing: '#94A3B8' };
const CORRECT = ['strong_correct', 'directionally_correct', 'flat_correct'];

/** Trailing mean over up to `window` values; at least 2 values are needed (pandas rolling(window, min_periods=2)). */
export function rollingMean(values: number[], window: number): (number | null)[] {
  return values.map((_, i) => {
    const slice = values.slice(Math.max(0, i - window + 1), i + 1);
    return slice.length < 2 ? null : slice.reduce((a, b) => a + b, 0) / slice.length;
  });
}

const byDate = (a: Point, b: Point) => (a.date ?? '').localeCompare(b.date ?? '');
const hline = (y: number, color: string, text: string) => ({
  type: 'line' as const,
  xref: 'paper' as const,
  x0: 0,
  x1: 1,
  y0: y,
  y1: y,
  line: { color, dash: 'dot' as const, width: 1 },
  name: text,
});
const note = (y: number, color: string, text: string) => ({
  xref: 'paper' as const,
  x: 1,
  y,
  text,
  showarrow: false,
  xanchor: 'left' as const,
  font: { size: 10, color },
});
const TREND_LAYOUT: Partial<Layout> = {
  margin: { t: 20, b: 50, l: 60, r: 140 },
  legend: { orientation: 'h', y: -0.25, font: { size: 11 } },
  hovermode: 'x unified',
  xaxis: { title: { text: 'Prediction Date' } },
};

export interface TrendOpts {
  points: Point[];
  rolling: Rolling[];
  horizons: number[];
  window: number;
  showPoints: boolean;
  showAggregate: boolean;
}

function scoreTrend(o: TrendOpts, key: 'brier_score' | 'log_loss', aggKey: 'brier_score' | 'mean_log_loss'): Data[] {
  const out: Data[] = [];
  for (const h of o.horizons) {
    const sub = o.points.filter((p) => p.horizon_days === h && p[key] !== null && p[key] !== undefined).sort(byDate);
    const color = hColor(h);
    if (o.showPoints && sub.length)
      out.push({
        type: 'scatter',
        mode: 'markers',
        x: sub.map((p) => p.date ?? null),
        y: sub.map((p) => p[key] ?? null),
        name: `${hLabel(h)} — each prediction`,
        marker: { size: 7, color, opacity: 0.5 },
      });
    if (sub.length >= 3)
      out.push({
        type: 'scatter',
        mode: 'lines',
        x: sub.map((p) => p.date ?? null),
        y: rollingMean(
          sub.map((p) => p[key] as number),
          o.window,
        ),
        name: `${hLabel(h)} — rolling avg`,
        line: { color, width: 2.5 },
      });
  }
  if (o.showAggregate)
    for (const h of o.horizons) {
      const r = o.rolling.filter((x) => x.horizon_days === h && x[aggKey] !== null && x[aggKey] !== undefined);
      if (r.length)
        out.push({
          type: 'scatter',
          mode: 'lines+markers',
          x: r.map((x) => x.metric_date ?? null),
          y: r.map((x) => x[aggKey] ?? null),
          name: `${hLabel(h)} — rolling metric`,
          line: { color: hColor(h), width: 2, dash: 'dashdot' },
          marker: { size: 5, symbol: 'diamond' },
        });
    }
  return out;
}

export function brierFig(o: TrendOpts): Fig {
  return {
    data: scoreTrend(o, 'brier_score', 'brier_score'),
    height: 360,
    layout: {
      ...TREND_LAYOUT,
      yaxis: { range: [0, 0.5], title: { text: 'Brier Score' }, gridcolor: '#F1F5F9' },
      shapes: [hline(0.18, '#16A34A', ''), hline(0.2, '#D97706', ''), hline(0.25, '#DC2626', '')],
      annotations: [
        note(0.18, '#16A34A', 'Skill threshold (0.18)'),
        note(0.2, '#D97706', 'Coin-flip threshold (0.20)'),
        note(0.25, '#DC2626', 'Worse-than-random (0.25)'),
      ],
    },
  };
}

export function logLossFig(o: TrendOpts): Fig {
  const flip = Math.log(2);
  return {
    data: scoreTrend(o, 'log_loss', 'mean_log_loss'),
    height: 360,
    layout: {
      ...TREND_LAYOUT,
      yaxis: { title: { text: 'Log-Loss' }, gridcolor: '#F1F5F9' },
      shapes: [hline(flip, '#94A3B8', ''), hline(0.5, '#16A34A', '')],
      annotations: [
        note(flip, '#94A3B8', `Coin-flip baseline (${flip.toFixed(2)})`),
        note(0.5, '#16A34A', 'Useful signal (0.50)'),
      ],
    },
  };
}

export function directionalFig(o: TrendOpts): Fig {
  const data: Data[] = [];
  for (const h of o.horizons) {
    const sub = o.points.filter((p) => p.horizon_days === h).sort(byDate);
    if (sub.length < 2) continue;
    const correct = sub.map((p) => (p.outcome && CORRECT.includes(p.outcome) ? 1 : 0));
    data.push({
      type: 'scatter',
      mode: 'lines+markers',
      x: sub.map((p) => p.date ?? null),
      y: rollingMean(correct, o.window),
      name: hLabel(h),
      line: { color: hColor(h), width: 2.5 },
      marker: { size: 5, color: hColor(h) },
    });
  }
  if (o.showAggregate)
    for (const h of o.horizons) {
      const r = o.rolling.filter(
        (x) => x.horizon_days === h && x.directional_accuracy !== null && x.directional_accuracy !== undefined,
      );
      if (r.length)
        data.push({
          type: 'scatter',
          mode: 'lines+markers',
          x: r.map((x) => x.metric_date ?? null),
          y: r.map((x) => x.directional_accuracy ?? null),
          name: `${hLabel(h)} — rolling metric`,
          line: { color: hColor(h), width: 2, dash: 'dashdot' },
          marker: { size: 5, symbol: 'diamond' },
        });
    }
  return {
    data,
    height: 320,
    layout: {
      ...TREND_LAYOUT,
      yaxis: { range: [0, 1.05], title: { text: 'Directional Accuracy' }, tickformat: '.2%', gridcolor: '#F1F5F9' },
      shapes: [hline(0.6, '#16A34A', '')],
      annotations: [note(0.6, '#16A34A', '60% target')],
    },
  };
}

/** Predicted-range midpoint vs actual return, in percent; one trace per outcome; marker size = conviction. Only rows with all three values. */
export function scatterFig(points: Point[]): Fig | null {
  const rows = points.filter(
    (p) => p.actual_return != null && p.predicted_return_low != null && p.predicted_return_high != null,
  );
  if (!rows.length) return null;
  const mid = (p: Point) => (((p.predicted_return_low as number) + (p.predicted_return_high as number)) / 2) * 100;
  const all = rows.flatMap((p) => [mid(p), (p.actual_return as number) * 100]);
  const lo = Math.min(...all) - 1;
  const hi = Math.max(...all) + 1;
  const data: Data[] = [
    {
      type: 'scatter',
      mode: 'lines',
      x: [lo, hi],
      y: [lo, hi],
      line: { color: '#94A3B8', dash: 'dash', width: 1.5 },
      name: 'Perfect prediction',
      hoverinfo: 'skip',
    },
  ];
  for (const outcome of [...new Set(rows.map((p) => p.outcome ?? 'unknown'))].sort()) {
    const g = rows.filter((p) => (p.outcome ?? 'unknown') === outcome);
    const color = SCATTER_COLORS[outcome] ?? '#94A3B8';
    data.push({
      type: 'scatter',
      mode: 'markers',
      x: g.map(mid),
      y: g.map((p) => (p.actual_return as number) * 100),
      name: outcome.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
      marker: { size: g.map((p) => Math.max(6, Math.min(18, (p.conviction_score ?? 5) * 1.5))), color, opacity: 0.8 },
    });
  }
  return {
    data,
    height: 420,
    layout: {
      xaxis: { title: { text: 'Predicted Return Midpoint (%)' }, gridcolor: '#F1F5F9', zeroline: false },
      yaxis: { title: { text: 'Actual Return (%)' }, gridcolor: '#F1F5F9', zeroline: false },
      margin: { t: 20, b: 60, l: 60, r: 30 },
      legend: { orientation: 'h', y: -0.22, font: { size: 11 } },
    },
  };
}

export function volumeFig(vol: Volume[]): Fig {
  const data: Data[] = [...new Set(vol.map((v) => v.horizon_days))]
    .sort((a, b) => a - b)
    .map((h) => {
      const g = vol.filter((v) => v.horizon_days === h);
      return {
        type: 'bar',
        x: g.map((v) => v.date),
        y: g.map((v) => v.n),
        name: `${h}d`,
        marker: { color: hColor(h) },
      } as Data;
    });
  return {
    data,
    height: 350,
    layout: {
      barmode: 'stack',
      xaxis: { title: { text: 'Date' } },
      yaxis: { title: { text: 'Predictions' } },
      margin: { t: 20, b: 40 },
    },
  };
}

export function reliabilityFig(bins: Reliability[]): Fig {
  return {
    height: 480,
    data: [
      {
        type: 'scatter',
        mode: 'lines',
        x: [0, 1],
        y: [0, 1],
        line: { color: '#94A3B8', dash: 'dash', width: 1.5 },
        name: 'Perfect calibration',
      },
      {
        type: 'scatter',
        x: [0, 1, 1, 0],
        y: [0, 0, 1, 0],
        fill: 'toself',
        fillcolor: 'rgba(239,68,68,0.06)',
        line: { width: 0 },
        name: 'Overconfident zone',
      },
      {
        type: 'scatter',
        x: [0, 0, 1, 0],
        y: [0, 1, 1, 0],
        fill: 'toself',
        fillcolor: 'rgba(34,197,94,0.06)',
        line: { width: 0 },
        name: 'Underconfident zone',
      },
      {
        type: 'scatter',
        mode: 'lines+markers',
        x: bins.map((b) => b.mean_stated),
        y: bins.map((b) => b.actual_hit_rate),
        name: 'APEX calibration',
        marker: { size: bins.map((b) => Math.max(8, Math.min(24, b.n / 3))), color: '#2563EB' },
        line: { color: '#2563EB', width: 2 },
        text: bins.map(
          (b) =>
            `bin ${b.bin_label}<br>N=${b.n}<br>stated ${(b.mean_stated * 100).toFixed(2)}%<br>actual ${(b.actual_hit_rate * 100).toFixed(2)}%`,
        ),
      },
    ],
    layout: {
      xaxis: { title: { text: 'Stated p_up Confidence' }, range: [-0.02, 1.02], tickformat: '.2%' },
      yaxis: { title: { text: "Actual 'Up' Hit Rate" }, range: [-0.02, 1.12], tickformat: '.2%' },
      legend: { orientation: 'h', y: -0.18 },
      margin: { t: 20, l: 60, r: 20, b: 60 },
    },
  };
}

export function convictionFig(bins: Conviction[]): Fig {
  return {
    height: 360,
    data: [
      {
        type: 'scatter',
        mode: 'lines',
        x: [0, 10],
        y: [0.5, 1.0],
        line: { color: '#94A3B8', dash: 'dash', width: 1 },
        name: 'Perfect calibration',
      },
      {
        type: 'scatter',
        mode: 'text+lines+markers',
        x: bins.map((b) => b.mid),
        y: bins.map((b) => b.accuracy),
        text: bins.map((b) => `N=${b.n}`),
        textposition: 'top center',
        marker: { size: 10, color: '#2563EB' },
        line: { color: '#2563EB', width: 2 },
        name: 'Observed accuracy',
      },
    ],
    layout: {
      xaxis: { title: { text: 'Conviction Score Bucket (0–10)' }, range: [0, 10] },
      yaxis: { title: { text: 'Directional Accuracy' }, range: [0, 1.15], tickformat: '.2%' },
      legend: { orientation: 'h', y: -0.2 },
      margin: { t: 10 },
    },
  };
}

export function histogramFig(
  values: number[],
  color: string,
  title: string,
  xTitle: string,
  marks: [number, string, string][],
): Fig {
  return {
    height: 300,
    data: [{ type: 'histogram', x: values, nbinsx: 20, marker: { color }, opacity: 0.75 }],
    layout: {
      title: { text: title },
      xaxis: { title: { text: xTitle } },
      yaxis: { title: { text: 'Count' } },
      margin: { t: 40, b: 40 },
      shapes: marks.map(([x, c]) => ({
        type: 'line' as const,
        yref: 'paper' as const,
        x0: x,
        x1: x,
        y0: 0,
        y1: 1,
        line: { color: c, dash: 'dot' as const, width: 1 },
      })),
      annotations: marks.map(([x, c, t]) => ({
        x,
        yref: 'paper' as const,
        y: 1,
        text: t,
        showarrow: false,
        font: { size: 10, color: c },
      })),
    },
  };
}

export function outcomesFig(rows: { outcome: string; count: number; streak_count: number }[]): Fig {
  const total = rows.reduce((a, r) => a + r.count, 0) || 1;
  return {
    height: 320,
    data: [
      {
        type: 'bar',
        x: rows.map((r) => OUTCOME_LABELS[r.outcome] ?? r.outcome),
        y: rows.map((r) => r.count),
        marker: { color: rows.map((r) => OUTCOME_COLORS[r.outcome] ?? '#94A3B8') },
        text: rows.map((r) =>
          r.count ? `${r.count} (${Math.round((r.count / total) * 100)}%, ${r.streak_count} streaks)` : '0',
        ),
        textposition: 'outside',
      },
    ],
    layout: {
      yaxis: { title: { text: 'Predictions' }, gridcolor: '#F1F5F9' },
      margin: { t: 30, b: 40, l: 50, r: 20 },
      showlegend: false,
    },
  };
}

export function returnsFig(
  rows: { recommendation: string; avg_return?: number | null; n: number; streak_n: number }[],
): Fig {
  return {
    height: 320,
    data: [
      {
        type: 'bar',
        x: rows.map((r) =>
          r.recommendation
            .replace(/_/g, ' ')
            .toLowerCase()
            .replace(/\b\w/g, (c) => c.toUpperCase()),
        ),
        // an unknown average draws no bar (the Streamlit chart drew 0 here; unknown must not read as zero)
        y: rows.map((r) => (r.avg_return == null ? null : r.avg_return * 100)),
        marker: { color: rows.map((r) => REC_COLORS[r.recommendation] ?? '#94A3B8') },
        text: rows.map((r) =>
          r.avg_return == null
            ? 'no data'
            : `${r.avg_return >= 0 ? '+' : ''}${(r.avg_return * 100).toFixed(2)}% (n=${r.n}, streaks=${r.streak_n})${r.streak_n < 30 ? ' ⚠ thin sample' : ''}`,
        ),
        textposition: 'outside',
      },
    ],
    layout: {
      yaxis: { title: { text: 'Avg realized return (%)' }, gridcolor: '#F1F5F9' },
      margin: { t: 30, b: 40, l: 50, r: 20 },
      showlegend: false,
    },
  };
}
