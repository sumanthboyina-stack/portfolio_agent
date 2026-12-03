import type { components } from '@/api/schema';
import { VERDICT_COLORS } from './helpers';

type Cell = components['schemas']['ScoreCell'];
export interface GridRow {
  title: string;
  tooltip: string;
  cells: Cell[];
}

/** The shared "checks x horizons" grid (validation_grid.py). Hover text is the native title attribute, as on the Streamlit page. */
export function Grid({ columns, rows }: { columns: { label: string; tooltip: string }[]; rows: GridRow[] }) {
  return (
    <div className="table-wrap">
      <table className="grid-table">
        <thead>
          <tr>
            <th aria-label="Row" />
            {columns.map((c) => (
              <th key={c.label} title={c.tooltip}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.title}>
              <td className="rowhead" title={r.tooltip}>
                {r.title} <span className="info">ⓘ</span>
              </td>
              {r.cells.map((c, i) => {
                const color = VERDICT_COLORS[c.verdict] ?? '#64748B';
                return (
                  <td key={`${c.key}-${i}`} title={c.tooltip}>
                    <div className="cell-value">{c.display}</div>
                    <span className="verdict" style={{ background: `${color}22`, color, borderColor: `${color}66` }}>
                      {c.verdict}
                    </span>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
