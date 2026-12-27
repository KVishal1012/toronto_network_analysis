/**
 * Side-by-Side Ward / Neighbourhood Comparison Panel across 8 Verified Civic Domains.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { ArrowLeftRight, X } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChartCard } from './ChartCard';
import { FUTURISTIC_COLORS, getAxisTick, getBarCursor, getGridStroke, getTooltipStyle } from './chartFormat';
import type { AreaCompareResponse, DashboardTheme } from './dashboardTypes';

interface AreaComparePanelProps {
  data: AreaCompareResponse | null;
  loading: boolean;
  theme: DashboardTheme;
  onSwapAreas: () => void;
  onClose: () => void;
}

export function AreaComparePanel({
  data,
  loading,
  theme,
  onSwapAreas,
  onClose,
}: AreaComparePanelProps) {
  const gridStroke = getGridStroke(theme);
  const axisTick = getAxisTick(theme, 10.5);
  const barCursor = getBarCursor(theme);
  const tooltipStyle = getTooltipStyle(theme);

  const chartRows =
    data?.metrics
      .filter((m) => m.higher_is_better !== null)
      .map((m) => ({
        name: m.label.split('(')[0].trim().slice(0, 18),
        aPct: m.percentile_a,
        bPct: m.percentile_b,
      })) ?? [];

  return (
    <section className="cd-compare-panel" data-testid="area-compare-panel">
      <div className="cd-compare-header">
        <div>
          <div className="cd-compare-title-row">
            <h2>
              {data ? `Area Comparison: ${data.label_a} vs ${data.label_b}` : 'Loading Area Comparison…'}
            </h2>
            {data && (
              <span className="cd-filter-chip">
                {data.level === 'neighbourhood' ? '158 Neighbourhoods' : '25 Wards'}
              </span>
            )}
          </div>
          <p className="cd-card-subtitle">
            Verified side-by-side comparison across safety, mobility, affordable housing, waste, healthcare &amp; green space.
          </p>
        </div>
        <div className="cd-card-actions">
          <button type="button" className="cd-btn" onClick={onSwapAreas} disabled={loading}>
            <ArrowLeftRight size={13} /> Swap Areas
          </button>
          <button type="button" className="cd-btn" aria-label="Close area comparison" onClick={onClose}>
            <X size={13} /> Close
          </button>
        </div>
      </div>

      {data && (
        <div className="cd-grid-2">
          <ChartCard
            title="Relative Citywide Percentile (Higher = Stronger)"
            subtitle={`${data.label_a} vs ${data.label_b}`}
            showImageExport={false}
          >
            <div style={{ width: '100%', height: 270 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chartRows} margin={{ top: 8, right: 16, left: 0, bottom: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" vertical={false} stroke={gridStroke} />
                  <XAxis dataKey="name" tick={axisTick} angle={-18} textAnchor="end" height={54} axisLine={{ stroke: gridStroke }} tickLine={false} />
                  <YAxis domain={[0, 100]} tick={axisTick} axisLine={false} tickLine={false} />
                  <Tooltip {...tooltipStyle} cursor={barCursor} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="aPct" name={data.label_a} fill={FUTURISTIC_COLORS.cyan} radius={[4, 4, 0, 0]} />
                  <Bar dataKey="bPct" name={data.label_b} fill={FUTURISTIC_COLORS.violet} radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </ChartCard>

          <ChartCard
            title="8-Domain Side-by-Side Metrics"
            subtitle="Exact counts, ranks, and differences."
            showImageExport={false}
            csvRows={data.metrics as unknown as Record<string, unknown>[]}
            csvFilename={`aster-civic-compare-${data.area_a}-vs-${data.area_b}.csv`}
          >
            <div className="cd-table-wrap">
              <table className="cd-table">
                <thead>
                  <tr>
                    <th>Civic Domain</th>
                    <th className="cd-num">{data.label_a.split('—')[0].trim()}</th>
                    <th className="cd-num">{data.label_b.split('—')[0].trim()}</th>
                    <th className="cd-num">Diff (A−B)</th>
                  </tr>
                </thead>
                <tbody>
                  {data.metrics.map((m) => (
                    <tr key={m.id}>
                      <td>{m.label}</td>
                      <td className="cd-num">
                        {m.display_a} <span style={{ color: 'var(--cd-text-subtle)', fontSize: 10 }}>#{m.rank_a}</span>
                      </td>
                      <td className="cd-num">
                        {m.display_b} <span style={{ color: 'var(--cd-text-subtle)', fontSize: 10 }}>#{m.rank_b}</span>
                      </td>
                      <td className="cd-num">{m.diff > 0 ? `+${m.diff.toLocaleString()}` : m.diff.toLocaleString()}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ChartCard>
        </div>
      )}
    </section>
  );
}
