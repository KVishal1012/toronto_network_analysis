// Proprietary Commercial Configuration — Toronto Urban & Subsurface Intelligence
// Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const modeEnv = loadEnv(mode, process.cwd(), 'VITE_');
  const privateEnv = loadEnv('private', process.cwd(), 'VITE_');
  const isCivicStandalone =
    (process.env.VITE_SHOW_TWIN_SWITCH ?? modeEnv.VITE_SHOW_TWIN_SWITCH ?? '') === 'false';
  const googleMapsApiKey = (
    modeEnv.VITE_GOOGLE_MAPS_API_KEY ||
    privateEnv.VITE_GOOGLE_MAPS_API_KEY ||
    ''
  ).trim();

  return {
    base: '/',
    publicDir: isCivicStandalone ? 'public-civic' : 'public',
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
      port: 5180,
      strictPort: true,
      proxy: {
        '/v1': 'http://127.0.0.1:8050',
      },
    },
    preview: {
      host: '127.0.0.1',
      port: 5180,
      strictPort: true,
      proxy: {
        '/v1': 'http://127.0.0.1:8050',
      },
    },
    build: {
      outDir: 'dist-world',
      rollupOptions: {
        input: 'world.html',
        output: {
          manualChunks: {
            'vendor-react': ['react', 'react-dom', 'lucide-react'],
            'vendor-charts': ['recharts'],
            'vendor-maplibre': ['maplibre-gl'],
            'vendor-3d': ['three', 'cesium'],
          },
        },
      },
    },
  };
});
