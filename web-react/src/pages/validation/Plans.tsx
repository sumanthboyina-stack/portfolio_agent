import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { PlotlyChart } from '@/components/PlotlyChart';
import { Alert, DataTable, ErrorNotice, type Column } from '@/components/ui';
import { Grid } from './Grid';
import { forecastDates, hLabel } from './helpers';

type S = components['schemas'];
type Plans = S['PlansResponse'];
type Band = S['ConvictionBand'];
type Banner = S['CapBanner'];

export function CapBanner() {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ['val-cap-banner'],
    queryFn: () => api.get<Banner>('/validation-board/cap-banner'),
    staleTime: 60_000,
  });
  const sw = useMutation({
    mutationFn: () => api.post<Banner>('/validation-board/cap-mode'),
    onSuccess: (b) => qc.setQueryData(['val-cap-banner'], b),
  });
  if (q.isError) return null; // the recommendation is advice: it must never take the page down
  if (!q.data) return null;
  const b = q.data;
  if (!b.recommend) {
    return sw.isSuccess ? (
      <Alert kind="success">
        sim_guardrail_mode is now cap. New forecasts with a flagged disagreement will be capped.
      </Alert>
    ) : null;
  }
  return (
    <div className="alert warning banner" role="status">
      <strong>Recommend sim_guardrail_mode = cap.</strong> Calls the simulation disagreed with reached their target
      significantly less often than confident calls it agreed with, in {b.weeks_significant} of the last{' '}
      {b.weeks_checked} weekly reports{b.detail ? ` (${b.detail})` : ''}. In cap mode such calls are limited to
      conviction 5; their raw conviction is kept.
      {b.is_admin && (
        <div>
          <button className="btn" onClick={() => sw.mutate()} disabled={sw.isPending}>
            Switch to cap mode
          </button>
        </div>
      )}
      {sw.isError && <ErrorNotice error={sw.error} />}
    </div>
  );
}

const CONV_COLS: Column<Band>[] = [
  { key: 'band', header: 'Conviction', render: (r) => r.band },
  { key: 'n', header: 'Plans', align: 'right', render: (r) => r.n },
  {
    key: 't',
    header: 'Target hit (%)',
    align: 'right',
    render: (r) => (r.target_pct !== null && r.target_pct !== undefined ? r.target_pct : '—'),
  },
  { key: 'r', header: '95% range', render: (r) => r.range ?? '—' },
];

export function PlansTab() {
  const q = useQuery({
    queryKey: ['val-plans'],
    queryFn: () => api.get<Plans>('/validation-board/plans'),
    staleTime: 300_000,
  });
  if (q.isLoading) {
    return (
      <p className="muted" role="status">
        Scoring plans…
      </p>
    );
  }
  if (q.isError || !q.data) return <ErrorNotice error={q.error} />;
  const p = q.data;
  const intro = (
    <p>
      <strong>Plans</strong> are the target / stop levels APEX proposes for a stock, and the <strong>simulator</strong>{' '}
      replays history to estimate the chance each plan reaches its target. This page checks, once plans have played out,
      whether those chances and the model&apos;s conviction held up.
    </p>
  );
  if (!p.has_plans) {
    return (
      <div>
        {intro}
        <p className="alert info">
          No plans have played out yet. They are scored after their time stop (5, 21 or 63 trading days).
        </p>
      </div>
    );
  }
  const hl = `${forecastDates(p.n_dates)} so far (${hLabel(p.best_horizon)} plans)`;
  const d = p.details;
  return (
    <div>
      {intro}
      {p.level === 'too_early' ? (
        <Alert kind="warning">{hl}. Too early to judge; treat the numbers as a preview.</Alert>
      ) : p.level === 'early' ? (
        <Alert kind="info">
          {hl}. Still early; firm conclusions need {p.established_dates}+ forecast dates.
        </Alert>
      ) : (
        <Alert kind="success">{hl}.</Alert>
      )}
      <Grid
        columns={(p.columns ?? []).map((c) => ({ label: c.label, tooltip: c.tooltip }))}
        rows={(p.rows ?? []).map((r) => ({ title: r.title, tooltip: r.items[0]?.row_tooltip ?? '', cells: r.items }))}
      />
      <p className="caption">Hover any number for what it means and its likely range.</p>
      {d && (
        <details className="card">
          <summary>Details ({hLabel(p.best_horizon)} plans)</summary>
          <div className="metrics" style={{ marginTop: 12 }}>
            <div title="Realized target hits minus the simulator's chance, averaged over plans.">
              <div className="metric-label">Edge over the simulator</div>
              <div className="metric-value">{d.edge_headline}</div>
            </div>
            <div>
              <div className="metric-label">Target actually hit</div>
              <div className="metric-value">{d.realized}</div>
            </div>
            <div>
              <div className="metric-label">Simulator said</div>
              <div className="metric-value">{d.simulator_said}</div>
            </div>
          </div>
          <p className="caption">
            {d.edge_reading} 95% range {d.edge_range} · {d.edge_n} plans.
          </p>
          <p>
            <strong>Is the simulator&apos;s chance right?</strong> Dots on the dashed line mean it was.
          </p>
          <PlotlyChart
            label="Simulator reliability: predicted chance of hitting the target against the realized rate"
            height={320}
            data={[
              {
                x: [0, 1],
                y: [0, 1],
                type: 'scatter',
                mode: 'lines',
                line: { dash: 'dash', color: '#94A3B8' },
                name: 'Perfectly calibrated',
              },
              ...(d.reliability.length
                ? [
                    {
                      x: d.reliability.map((r) => r.mean_pred),
                      y: d.reliability.map((r) => r.realized),
                      type: 'scatter' as const,
                      mode: 'markers+lines' as const,
                      name: 'Realized',
                      marker: { size: d.reliability.map((r) => Math.min(8 + r.n ** 0.5 * 2, 30)), color: '#2563EB' },
                      error_y: {
                        type: 'data' as const,
                        symmetric: false,
                        array: d.reliability.map((r) => (r.hi !== null && r.hi !== undefined ? r.hi - r.realized : 0)),
                        arrayminus: d.reliability.map((r) =>
                          r.lo !== null && r.lo !== undefined ? r.realized - r.lo : 0,
                        ),
                        color: '#93C5FD',
                      },
                      text: d.reliability.map((r) => `n=${r.n}`),
                      hovertemplate: 'predicted %{x:.0%}<br>realized %{y:.0%}<br>%{text}<extra></extra>',
                    },
                  ]
                : []),
            ]}
            layout={{
              margin: { l: 50, r: 10, t: 10, b: 50 },
              xaxis: { title: { text: 'Simulated P(target first)' }, tickformat: '.0%', range: [0, 1] },
              yaxis: { title: { text: 'Realized TARGET rate' }, tickformat: '.0%', range: [0, 1] },
              legend: { orientation: 'h', y: -0.25 },
            }}
          />
          <p>
            <strong>Does higher conviction hit targets more often?</strong>
          </p>
          <DataTable rows={d.conviction} columns={CONV_COLS} rowKey={(r) => r.band} />
          <p className="caption">
            {d.blend.status !== 'ok'
              ? `Blended chance: not enough played-out plans yet (${d.blend.n} of ${d.blend.min_n ?? '—'}).`
              : d.blend.valid
                ? 'Blended chance: it beats the simulator alone, so it is shown next to the replay on prediction cards.'
                : 'Blended chance: it has not beaten the simulator alone, so it is not shown on prediction cards.'}
          </p>
        </details>
      )}
    </div>
  );
}
