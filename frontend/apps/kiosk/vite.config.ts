import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

// Il kiosk è servito da Caddy sotto / sull'ascoltatore locale e sotto /hub/
// nella console (modalità hub). L'API è sulla stessa origine (/api/v1 e
// /api/v1/ws). In sviluppo si può puntare un backend
// vero con LUMA_API=http://host:porta npm run dev.
const api = process.env.LUMA_API;

export default defineConfig({
  plugins: [svelte()],
  base: './',
  build: {
    target: 'chrome120',
    outDir: 'dist',
    emptyOutDir: true,
    assetsInlineLimit: 2048,
    cssCodeSplit: false,
    reportCompressedSize: false,
  },
  server: {
    port: 5173,
    host: true,
    proxy: api ? { '/api': { target: api, ws: true, changeOrigin: false } } : undefined,
  },
  preview: { port: 4173, host: true },
});
