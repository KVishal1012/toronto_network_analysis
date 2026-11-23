// Proprietary Commercial Configuration — Toronto Urban & Subsurface Intelligence
// Copyright (c) 2026 Koushik Annamalai. All Rights Reserved.
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  base: '/',
  publicDir: 'public',
  define: {
    CESIUM_BASE_URL: JSON.stringify('/cesium/'),
  },
  plugins: [react()],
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
    },
  },
});
