/**
 * Commercial RFC-4180 CSV & Text Dossier Export Utilities.
 * Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
 */

function escapeCsvCell(value: unknown): string {
  if (value === null || value === undefined) return '';
  const text = String(value);
  if (/[",\n\r]/.test(text)) {
    return `"${text.replace(/"/g, '""')}"`;
  }
  return text;
}

export function downloadTextFile(filename: string, content: string, mimeType = 'text/plain;charset=utf-8') {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

export function exportRowsToCsv<T extends object>(
  filename: string,
  columns: { key: keyof T; header: string }[],
  rows: T[]
) {
  const headerLine = columns.map((c) => escapeCsvCell(c.header)).join(',');
  const lines = rows.map((row) =>
    columns.map((c) => escapeCsvCell(row[c.key])).join(',')
  );
  const csvContent = '\uFEFF' + [headerLine, ...lines].join('\r\n');
  downloadTextFile(filename, csvContent, 'text/csv;charset=utf-8');
}
