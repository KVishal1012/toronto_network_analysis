// Standalone Vite Build Config — ASTER Twin (Toronto 3D Spatial Explorer)
// Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const modeEnv = loadEnv(mode, process.cwd(), 'VITE_');
  const privateEnv = loadEnv('private', process.cwd(), 'VITE_');
  const googleMapsApiKey = (
    modeEnv.VITE_GOOGLE_MAPS_API_KEY ||
    privateEnv.VITE_GOOGLE_MAPS_API_KEY ||
    ''
  ).trim();

  return {
    base: '/',
    publicDir: 'public',
    define: {
      CESIUM_BASE_URL: JSON.stringify('/cesium/'),
      'import.meta.env.VITE_GOOGLE_MAPS_API_KEY': JSON.stringify(googleMapsApiKey),
    },
    plugins: [react()],
    optimizeDeps: {
      exclude: ['maplibre-gl'],
    },
    server: {
      host: '127.0.0.1',
      port: 5182,
      strictPort: true,
      proxy: {
        '/v1': 'http://127.0.0.1:8050',
      },
    },
    preview: {
      host: '127.0.0.1',
      port: 5182,
      strictPort: true,
      proxy: {
        '/v1': 'http://127.0.0.1:8050',
      },
    },
    build: {
      outDir: 'dist-twin',
      emptyOutDir: true,
      rollupOptions: {
        input: 'twin.html',
        output: {
          manualChunks: {
            'vendor-react': ['react', 'react-dom', 'lucide-react'],
            'vendor-maplibre': ['maplibre-gl'],
            'vendor-3d': ['three', 'cesium'],
          },
        },
      },
    },
  };
});
