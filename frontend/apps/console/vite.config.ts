import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

// La console è servita da Caddy sotto / sulla rete di casa e nel tunnel;
// l'API è sulla stessa origine. In sviluppo: LUMA_API=http://hub:80 npm run dev.
const api = process.env.LUMA_API;

export default defineConfig({
  plugins: [svelte()],
  build: { target: 'es2022', outDir: 'dist', emptyOutDir: true },
  server: {
    port: 5174,
    proxy: api ? { '/api': { target: api, ws: true } } : undefined,
    // gli schemi JSON stanno in contracts/, fuori da frontend/
    fs: { allow: ['../../..'] },
  },
});
