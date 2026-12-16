// Avvio del kiosk: collegamento al backend (stessa origine, /api/v1) e
// montaggio dell'interfaccia. In sviluppo Vite inoltra /api allo stack
// indicato da LUMA_API (vedi vite.config.ts).
import '@luma/ui/stile.css';
import { mount } from 'svelte';
import App from './App.svelte';
import { luma } from './lib/luma.svelte';

const tema = new URLSearchParams(location.search).get('tema');

await luma.avvia();

// Nel kiosk il menu contestuale non serve.
document.addEventListener('contextmenu', (e) => e.preventDefault());

mount(App, {
  target: document.getElementById('app')!,
  props: { temaForzato: tema === 'chiaro' || tema === 'scuro' ? tema : null },
});
