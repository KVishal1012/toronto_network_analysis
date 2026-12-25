/**
 * Shared Recharts Formatting & Theme-Aware Tooltip Styling Helpers.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { CSSProperties } from 'react';
import type { DashboardTheme } from './dashboardTypes';

export function formatCompactNumber(val: number | string): string {
  const n = Number(val);
  if (!Number.isFinite(n)) return String(val ?? '');
  const abs = Math.abs(n);
  if (abs >= 1_000_000) {
    const m = n / 1_000_000;
    return `${Math.abs(m) >= 10 ? m.toFixed(0) : m.toFixed(1).replace(/\.0$/, '')}M`;
  }
  if (abs >= 10_000) {
    return `${(n / 1_000).toFixed(0)}K`;
  }
  if (abs >= 1_000) {
    return `${(n / 1_000).toFixed(1).replace(/\.0$/, '')}K`;
  }
  return n.toLocaleString();
}

export function getTooltipStyle(theme: DashboardTheme): {
  contentStyle: CSSProperties;
  labelStyle: CSSProperties;
  itemStyle: CSSProperties;
} {
  if (theme === 'dark') {
    return {
      contentStyle: {
        backgroundColor: '#0f172a',
        border: '1px solid rgba(148, 163, 184, 0.28)',
        borderRadius: '10px',
        boxShadow: '0 10px 25px rgba(0, 0, 0, 0.5)',
        color: '#f1f5f9',
        fontSize: '12px',
      },
      labelStyle: { color: '#93c5fd', fontWeight: 700, marginBottom: '4px' },
      itemStyle: { color: '#e2e8f0', padding: '1px 0' },
    };
  }
  return {
    contentStyle: {
      backgroundColor: 'rgba(255, 255, 255, 0.96)',
      border: '1px solid #cbd5e1',
      borderRadius: '10px',
      boxShadow: '0 10px 25px rgba(15, 23, 42, 0.1)',
      color: '#0f172a',
      fontSize: '12px',
    },
    labelStyle: { color: '#0f172a', fontWeight: 700, marginBottom: '4px' },
    itemStyle: { color: '#334155', padding: '1px 0' },
  };
}
