/**
 * Editorial BI Chart Card wrapper with official provenance badge, PNG/SVG export, and CSV export.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */
import { useRef, type ReactNode } from 'react';
import { Download, Image as ImageIcon } from 'lucide-react';
import { exportRowsToCsv } from '../csvExport';
import { exportChartAsPng, exportChartAsSvg, prefixExportFilename, sanitizeFilename } from './chartExport';
import type { DashboardTheme, ProvenanceBadge } from './dashboardTypes';

interface ChartCardProps {
  title: string;
  subtitle?: string;
  provenance?: ProvenanceBadge;
  theme?: DashboardTheme;
  headerRight?: ReactNode;
  csvRows?: Record<string, unknown>[];
  csvFilename?: string;
  showImageExport?: boolean;
  children: ReactNode;
  className?: string;
}

export function ChartCard({
  title,
  subtitle,
  provenance,
  theme = 'light',
  headerRight,
  csvRows,
  csvFilename,
  showImageExport = true,
  children,
  className = '',
}: ChartCardProps) {
  const bodyRef = useRef<HTMLDivElement>(null);

  return (
    <section className={`cd-card ${className}`}>
      <span className="cd-hud-corner-tl" aria-hidden="true" />
      <span className="cd-hud-corner-tr" aria-hidden="true" />
      <div className="cd-card-header">
        <div style={{ minWidth: 0 }}>
          <h3 className="cd-card-title">{title}</h3>
          {subtitle && <p className="cd-card-subtitle">{subtitle}</p>}
        </div>
        <div className="cd-card-actions">
          {headerRight}
          {showImageExport && (
            <>
              <button
                type="button"
                className="cd-btn cd-btn-sm"
                title="Download chart as PNG"
                onClick={() =>
                  exportChartAsPng(bodyRef.current, title, theme === 'dark' ? '#060d1f' : '#ffffff')
                }
              >
                <ImageIcon size={12} /> PNG
              </button>
              <button
                type="button"
                className="cd-btn cd-btn-sm"
                title="Download chart as SVG"
                onClick={() => exportChartAsSvg(bodyRef.current, title)}
              >
                SVG
              </button>
            </>
          )}
          {csvRows && csvRows.length > 0 && (
            <button
              type="button"
              className="cd-btn cd-btn-sm"
              title="Export underlying data as CSV"
              onClick={() => {
                const cols = Object.keys(csvRows[0] ?? {}).map((k) => ({ key: k, header: k }));
                const fname = prefixExportFilename(csvFilename || `${sanitizeFilename(title)}.csv`);
                exportRowsToCsv(fname, cols, csvRows);
              }}
            >
              <Download size={12} /> CSV
            </button>
          )}
        </div>
      </div>

      <div ref={bodyRef} className="cd-card-body">
        {children}
      </div>

      {provenance && (
        <div className="cd-card-footer">
          <span className="cd-prov-tag">
            Source: {provenance.source} · {provenance.coverage}
          </span>
          <span>
            {provenance.synced_at ? `Updated ${provenance.synced_at.slice(0, 10)}` : ''}
          </span>
        </div>
      )}
    </section>
  );
}
