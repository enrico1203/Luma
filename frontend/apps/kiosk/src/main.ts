// Avvio del kiosk. Con ?demo=1 (o VITE_LUMA_DEMO=1) usa il backend finto in
// memoria di @luma/api-client; ?scenario=nolink,firstboot,alarm prova i livelli.
import '@luma/ui/stile.css';
import { mount } from 'svelte';
import App from './App.svelte';
import { luma } from './lib/luma.svelte';
import { telecamera } from './lib/immagini';

const q = new URLSearchParams(location.search);
const demo = q.get('demo') === '1' || import.meta.env.VITE_LUMA_DEMO === '1';
const scenari = new Set((q.get('scenario') ?? '').split(',').filter(Boolean));
const tema = q.get('tema');

await luma.avvia({
  demo,
  scenario: {
    noLink: scenari.has('nolink'),
    firstBoot: scenari.has('firstboot'),
    alarm: scenari.has('alarm'),
    paused: scenari.has('paused'),
  },
  media: demo ? { cameraFrame: telecamera.grande, clipThumbnail: telecamera.mini } : undefined,
});

// Nel kiosk il menu contestuale e la selezione del testo non servono.
document.addEventListener('contextmenu', (e) => e.preventDefault());

mount(App, {
  target: document.getElementById('app')!,
  props: { temaForzato: tema === 'chiaro' || tema === 'scuro' ? tema : null },
});
