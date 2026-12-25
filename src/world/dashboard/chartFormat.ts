/**
 * Shared Recharts Holographic Formatting, Palette & HUD Tooltip Helpers.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import type { CSSProperties } from 'react';
import type { DashboardTheme } from './dashboardTypes';

export const FUTURISTIC_COLORS = {
  cyan: '#22d3ee',
  sky: '#38bdf8',
  cobalt: '#3b82f6',
  indigo: '#818cf8',
  violet: '#a855f7',
  crimson: '#fb3767',
  rose: '#f43f5e',
  amber: '#fbbf24',
  emerald: '#10b981',
  teal: '#14b8a6',
} as const;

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

export function getGridStroke(theme: DashboardTheme): string {
  return theme === 'dark' ? 'rgba(56, 189, 248, 0.11)' : 'rgba(15, 23, 42, 0.08)';
}

export function getAxisTick(
  theme: DashboardTheme,
  fontSize = 11
): { fill: string; fontSize: number; fontFamily: string } {
  return {
    fill: theme === 'dark' ? '#94a3b8' : '#475569',
    fontSize,
    fontFamily: "'JetBrains Mono', ui-monospace, monospace",
  };
}

export function getBarCursor(theme: DashboardTheme): { fill: string } {
  return {
    fill: theme === 'dark' ? 'rgba(34, 211, 238, 0.08)' : 'rgba(37, 99, 235, 0.06)',
  };
}

export function getLineCursor(theme: DashboardTheme): {
  stroke: string;
  strokeWidth: number;
  strokeDasharray: string;
} {
  return {
    stroke: theme === 'dark' ? 'rgba(34, 211, 238, 0.55)' : 'rgba(37, 99, 235, 0.4)',
    strokeWidth: 1,
    strokeDasharray: '4 4',
  };
}

export function getTooltipStyle(theme: DashboardTheme): {
  contentStyle: CSSProperties;
  labelStyle: CSSProperties;
  itemStyle: CSSProperties;
} {
  if (theme === 'dark') {
    return {
      contentStyle: {
        backgroundColor: 'rgba(5, 10, 24, 0.94)',
        border: '1px solid rgba(34, 211, 238, 0.38)',
        borderRadius: '12px',
        boxShadow: '0 14px 36px rgba(0, 0, 0, 0.65), 0 0 18px rgba(34, 211, 238, 0.16)',
        backdropFilter: 'blur(12px)',
        color: '#f1f5f9',
        fontSize: '12px',
        fontFamily: "'Plus Jakarta Sans', sans-serif",
      },
      labelStyle: {
        color: '#22d3ee',
        fontWeight: 700,
        marginBottom: '4px',
        fontFamily: "'JetBrains Mono', ui-monospace, monospace",
      },
      itemStyle: {
        color: '#e2e8f0',
        padding: '1px 0',
        fontFamily: "'JetBrains Mono', ui-monospace, monospace",
      },
    };
  }
  return {
    contentStyle: {
      backgroundColor: 'rgba(255, 255, 255, 0.94)',
      border: '1px solid rgba(37, 99, 235, 0.28)',
      borderRadius: '12px',
      boxShadow: '0 12px 28px rgba(15, 23, 42, 0.12)',
      backdropFilter: 'blur(10px)',
      color: '#0f172a',
      fontSize: '12px',
      fontFamily: "'Plus Jakarta Sans', sans-serif",
    },
    labelStyle: {
      color: '#1d4ed8',
      fontWeight: 700,
      marginBottom: '4px',
      fontFamily: "'JetBrains Mono', ui-monospace, monospace",
    },
    itemStyle: {
      color: '#1e293b',
      padding: '1px 0',
      fontFamily: "'JetBrains Mono', ui-monospace, monospace",
    },
  };
}
