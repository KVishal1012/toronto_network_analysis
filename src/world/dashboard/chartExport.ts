/**
 * Chart SVG/PNG export utilities for Recharts surfaces.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */

export function sanitizeFilename(name: string): string {
  return (
    name
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'chart'
  );
}

export function prefixExportFilename(name: string): string {
  const clean = name.trim();
  return clean.startsWith('aster-civic-') ? clean : `aster-civic-${clean}`;
}

export function exportChartAsSvg(container: HTMLElement | null, title: string): void {
  if (!container) return;
  const svg = container.querySelector('svg.recharts-surface') as SVGSVGElement | null;
  if (!svg) return;
  const clone = svg.cloneNode(true) as SVGSVGElement;
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  const serialized = new XMLSerializer().serializeToString(clone);
  const blob = new Blob([serialized], { type: 'image/svg+xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${prefixExportFilename(sanitizeFilename(title))}.svg`;
  a.click();
  URL.revokeObjectURL(url);
}

export function exportChartAsPng(
  container: HTMLElement | null,
  title: string,
  backgroundColor = '#ffffff'
): void {
  if (!container) return;
  const svg = container.querySelector('svg.recharts-surface') as SVGSVGElement | null;
  if (!svg) return;
  const rect = svg.getBoundingClientRect();
  const width = Math.max(400, Math.round(rect.width || 640));
  const height = Math.max(240, Math.round(rect.height || 320));
  const scale = 2;

  const clone = svg.cloneNode(true) as SVGSVGElement;
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  clone.setAttribute('width', String(width));
  clone.setAttribute('height', String(height));
  const serialized = new XMLSerializer().serializeToString(clone);
  const svgBlob = new Blob([serialized], { type: 'image/svg+xml;charset=utf-8' });
  const url = URL.createObjectURL(svgBlob);

  const img = new Image();
  img.onload = () => {
    const canvas = document.createElement('canvas');
    canvas.width = width * scale;
    canvas.height = height * scale;
    const ctx = canvas.getContext('2d');
    if (ctx) {
      ctx.fillStyle = backgroundColor;
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.scale(scale, scale);
      ctx.drawImage(img, 0, 0, width, height);
      const pngUrl = canvas.toDataURL('image/png');
      const a = document.createElement('a');
      a.href = pngUrl;
      a.download = `${prefixExportFilename(sanitizeFilename(title))}.png`;
      a.click();
    }
    URL.revokeObjectURL(url);
  };
  img.onerror = () => URL.revokeObjectURL(url);
  img.src = url;
}
