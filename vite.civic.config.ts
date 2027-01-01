// Standalone Vite Build Config — ASTER Civic (Zero Cesium / Three.js)
// Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  base: '/',
  publicDir: 'public-civic',
  plugins: [react()],
  optimizeDeps: {
    exclude: ['maplibre-gl'],
  },
  server: {
    host: '127.0.0.1',
    port: 5181,
    strictPort: true,
    proxy: {
      '/v1': 'http://127.0.0.1:8050',
    },
  },
  preview: {
    host: '127.0.0.1',
    port: 5181,
    strictPort: true,
    proxy: {
      '/v1': 'http://127.0.0.1:8050',
    },
  },
  build: {
    outDir: 'dist-world',
    emptyOutDir: true,
    rollupOptions: {
      input: 'civic.html',
      output: {
        manualChunks: {
          'vendor-react': ['react', 'react-dom', 'lucide-react'],
          'vendor-charts': ['recharts'],
          'vendor-maplibre': ['maplibre-gl'],
        },
      },
    },
  },
});
